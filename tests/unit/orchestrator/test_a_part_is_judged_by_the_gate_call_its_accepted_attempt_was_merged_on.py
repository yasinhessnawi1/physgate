"""Which gate call judged a part as a design holds it, read from the run's log alone.

A pass names no part, so the last record that names one may be of a value that was repaired
since. A part is judged by the call its accepted attempt was merged on. These tests build logs
line by line and hold the reading to each case where another call could be taken for that one: a
refused or an open attempt, a follow-up, a restarted module, a resume, an older revision, a call
on the whole design. Where there is doubt the part is left out, so what a page showed stays.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from synthetic_ledger import Log, record, result

from physgate.orchestrator.events import (
    AttemptReturned,
    GateRan,
    GateSkipped,
    Merged,
    Resumed,
    WriteDone,
    parse_events,
)
from physgate.orchestrator.gate_events import NodeGate, node_gates
from physgate.orchestrator.protocols import (
    CheckDetails,
    CheckRecord,
    ConservationDetails,
    EquilibriumDetails,
    LawDetails,
    LawInput,
    NumericOutput,
    PassDetails,
    PowerDetails,
    PropagationDetails,
    ReactionValue,
    Term,
    TimingDetails,
    UncheckedDetails,
    UnitDetails,
)

A, B = "electrical.battery", "electrical.driver"
RECORDED = sorted(
    path
    for folder in (
        "evaluation/whole/recorded_runs",
        "orchestrator/recorded",
        "orchestrator/assumptions_off_golden",
        "orchestrator/records_of_a_reopen_the_loop_could_not_carry_out",
        "manual/assembly_fixture",
    )
    for path in (Path(__file__).parents[1] / folder).glob("**/*.jsonl")
    if '"kind":"run_started"' in path.read_text().split("\n", 1)[0].replace(" ", "")
)


class Run(Log):
    """A log with the lines a merge is read from beside the gate's."""

    def judged(self, subtask: str, attempt: int, *records: CheckRecord) -> int:
        """A gate line with ``records``, or a pass over one thing; its sequence number."""
        checks = tuple(
            r.model_copy(update={"gate_mode": self.mode})
            for r in records or (record("pass", None),)
        )
        line = GateRan(
            **self.env(), subtask_id=subtask, attempt=attempt, result=result(checks, self.mode)
        )
        self.lines.append(line)
        return line.seq

    def merge(self, subtask: str, attempt: int) -> None:
        self.lines.append(
            Merged(
                **self.env(),
                subtask_id=subtask,
                attempt=attempt,
                attempt_commit="a" * 40,
                merge_commit="b" * 40,
            )
        )

    def accepted(
        self, subtask: str, attempt: int, writes: dict[str, int], *records: CheckRecord
    ) -> int:
        """One attempt from its session to its merge; its gate line's number."""
        self.session(subtask, attempt)
        seq = self.judged(subtask, attempt, *records)
        self.review(subtask, attempt, "pass")
        for node, revision in writes.items():
            self.wrote(subtask, attempt, node, revision)
        self.merge(subtask, attempt)
        return seq

    def refused(self, subtask: str, attempt: int, node: str) -> int:
        self.session(subtask, attempt)
        return self.judged(subtask, attempt, record("fail", node, mode=self.mode))

    def of(self, design: dict[str, int], head: int | None = None) -> dict[str, NodeGate]:
        return node_gates(self.lines, design, max(design.values()) if head is None else head)


def _noted(outcome: str, node: str | None) -> CheckRecord:
    """A warning or an unchecked record, of ``node`` or of none."""
    if outcome == "warn":
        failed = record("fail", node)
        return failed.model_copy(update={"outcome": "warn", "blocking": False})
    return CheckRecord(
        **{
            **dict(record("pass", None)),
            "outcome": "unchecked",
            "node": node,
            "details": UncheckedDetails(quantities=("mass",)),
        }
    )


def _together(seq: int) -> NodeGate:
    return NodeGate(seq=seq, named=False)


def _named(seq: int) -> NodeGate:
    return NodeGate(seq=seq, named=True)


# -- the accepted attempt's own call ---------------------------------------------------------


def test_a_part_refused_at_one_attempt_and_repaired_at_the_next_is_judged_by_the_next() -> None:
    run = Run(mode="on")
    run.refused("s1", 1, A)
    seq = run.accepted("s1", 2, {A: 1})
    assert run.of({A: 1}) == {A: _together(seq)}


@pytest.mark.parametrize("outcome", ["fail", "warn", "unchecked"])
def test_a_record_of_that_call_that_names_the_part_is_what_counts(outcome: str) -> None:
    run = Run()
    record_ = record("fail", A) if outcome == "fail" else _noted(outcome, A)
    seq = run.accepted("s1", 1, {A: 1, B: 2}, record("pass", None), record_)
    found = run.of({A: 1, B: 2})
    assert found[A] == _named(seq)
    # The other part: a call that failed, or found something, passed nothing on it.
    assert found.get(B) == (None if outcome == "fail" else _together(seq))


def test_a_call_that_failed_and_was_overruled_says_nothing_of_a_part_it_does_not_name() -> None:
    run = Run(mode="observe")
    run.refused("s1", 1, A)
    run.accepted("s1", 2, {A: 1}, record("fail", B))
    assert run.of({A: 1}) == {}


@pytest.mark.parametrize("outcome", ["fail", "warn"])
def test_a_finding_that_names_no_part_may_be_any_part_s(outcome: str) -> None:
    run = Run()
    record_ = record("fail", None) if outcome == "fail" else _noted(outcome, None)
    run.accepted("s1", 1, {A: 1}, record("pass", None), record_, _noted("unchecked", A))
    assert run.of({A: 1}) == {}


def test_a_call_that_looked_at_nothing_checked_no_part_with_others() -> None:
    run = Run()
    nothing = record("pass", None).model_copy(update={"details": PassDetails(evaluated=0)})
    run.accepted("s1", 1, {A: 1}, nothing)
    assert run.of({A: 1}) == {}
    run = Run()
    run.accepted("s1", 1, {A: 1}, _noted("unchecked", B))
    assert run.of({A: 1}) == {}


# -- attempts that are not the accepted one -----------------------------------------------------


@pytest.mark.parametrize("ending", ["refused", "open", "applying"])
def test_a_later_attempt_that_is_not_merged_judges_nothing(ending: str) -> None:
    """It failed, is still open, or was stopped while its writes were made."""
    run = Run(mode="on")
    seq = run.accepted("s1", 1, {A: 1})
    if ending == "refused":
        run.refused("s1", 2, A)
    else:
        run.session("s1", 2)
        run.judged("s1", 2)
    assert run.of({A: 1}) == {A: _together(seq)}
    if ending == "applying":
        run.wrote("s1", 2, A, 2)
        assert run.of({A: 2}) == {}, "the write is not of an accepted attempt yet"
        assert run.of({A: 1}) == {A: _together(seq)}


def test_a_follow_up_judges_what_it_wrote_and_leaves_the_rest_to_the_attempt_before() -> None:
    run = Run(mode="on")
    first = run.accepted("s1", 1, {A: 1, B: 2})
    second = run.accepted("s1", 2, {A: 3})
    assert run.of({A: 3, B: 2}) == {A: _together(second), B: _together(first)}


def test_a_follow_up_that_ended_without_a_merge_leaves_the_earlier_merge_standing() -> None:
    run = Run()
    seq = run.accepted("s1", 1, {A: 1}, record("pass", None), _noted("warn", A))
    run.refused("s1", 2, B)
    assert run.of({A: 1}) == {A: _named(seq)}


def test_a_restarted_module_s_part_is_judged_by_its_successor() -> None:
    run = Run(mode="on")
    for attempt in (1, 2, 3):
        run.refused("s1", attempt, A)
    seq = run.accepted("s1-again", 1, {A: 1})
    assert run.of({A: 1}) == {A: _together(seq)}


def test_a_part_written_by_several_modules_is_judged_by_the_one_whose_write_is_shown() -> None:
    run = Run()
    first = run.accepted("s1", 1, {A: 1}, record("fail", A))
    second = run.accepted("s2", 1, {A: 2})
    assert run.of({A: 2}) == {A: _together(second)}
    assert run.of({A: 1}) == {A: _named(first)}


def test_a_part_put_back_to_an_earlier_value_is_judged_by_the_attempt_that_put_it_back() -> None:
    run = Run()
    run.accepted("s1", 1, {A: 1})
    run.accepted("s1", 2, {A: 2})
    seq = run.accepted("s1", 3, {A: 3}, record("fail", A))
    assert run.of({A: 3}) == {A: _named(seq)}


# -- an older revision ---------------------------------------------------------------------------


def test_an_older_revision_is_judged_by_the_attempt_that_wrote_it_and_by_nothing_later() -> None:
    run = Run()
    first = run.accepted("s1", 1, {A: 1}, record("pass", None), _noted("warn", A))
    second = run.accepted("s2", 1, {B: 2}, record("fail", A))
    third = run.accepted("s1", 2, {A: 3})
    run.integration(record("fail", A, scope="system"), record("fail", B, scope="system"))
    whole = run.lines[-1].seq
    assert run.of({A: 1}) == {A: _named(first)}
    assert run.of({A: 1, B: 2}) == {A: _named(second)}, "the second call failed, B is not named"
    assert run.of({A: 3, B: 2}) == {A: _named(whole), B: _named(whole)}
    assert third < whole


# -- a finding is never hidden --------------------------------------------------------------------


def test_the_call_on_the_whole_design_that_names_the_part_is_never_hidden() -> None:
    run = Run()
    seq = run.accepted("s1", 1, {A: 1, B: 2})
    run.integration(record("fail", A, scope="system"))
    whole = run.lines[-1].seq
    assert run.of({A: 1, B: 2}) == {A: _named(whole), B: _together(seq)}


def test_only_the_last_call_on_the_whole_design_counts() -> None:
    """A module put back to work makes the call again, on the design as it then stands."""
    run = Run()
    seq = run.accepted("s1", 1, {A: 1})
    run.accepted("s2", 1, {B: 2})
    run.integration(record("fail", A, scope="system"))
    again = run.accepted("s2", 2, {B: 3})
    run.integration(record("pass", None, scope="system"))
    assert run.of({A: 1, B: 3}) == {A: _together(seq), B: _together(again)}


def test_another_module_s_accepted_call_that_names_the_part_as_it_stands_counts() -> None:
    run = Run()
    run.accepted("s1", 1, {A: 1})
    later = run.accepted("s2", 1, {B: 2}, record("pass", None), _noted("warn", A))
    assert run.of({A: 1, B: 2})[A] == _named(later)


def test_another_module_s_finding_on_the_value_before_the_repair_does_not_count() -> None:
    run = Run()
    run.accepted("s1", 1, {A: 1})
    run.accepted("s2", 1, {B: 2}, record("pass", None), _noted("warn", A))
    seq = run.accepted("s1", 2, {A: 3})
    assert run.of({A: 3, B: 2})[A] == _together(seq)


def test_a_call_that_judged_a_write_above_the_revision_shown_is_of_another_design() -> None:
    """Neither it nor its absence may stand in for the last call that judged the design shown."""
    run = Run()
    seq = run.accepted("s1", 1, {A: 1})
    run.accepted("s2", 1, {B: 2})
    run.accepted("s3", 1, {}, record("pass", None), _noted("warn", A))
    assert run.of({A: 1}) == {A: _together(seq)}
    run = Run()
    run.accepted("s1", 1, {A: 1})
    noted = run.accepted("s3", 1, {}, record("pass", None), _noted("warn", A))
    run.accepted("s2", 1, {B: 2})
    run.accepted("s3", 2, {})
    assert run.of({A: 1}) == {A: _named(noted)}


def test_an_older_revision_keeps_the_finding_of_the_whole_design_s_call_made_on_it() -> None:
    run = Run()
    run.accepted("s1", 1, {A: 1})
    run.integration(record("fail", A, scope="system"))
    whole = run.lines[-1].seq
    later = run.accepted("s1", 2, {A: 2})
    run.integration(record("pass", None, scope="system"))
    assert run.of({A: 1}) == {A: _named(whole)}
    assert run.of({A: 2}) == {A: _together(later)}


def test_the_gravest_record_counts_and_a_later_lighter_one_does_not_cover_it() -> None:
    run = Run()
    seq = run.accepted("s1", 1, {A: 1}, record("fail", A))
    run.integration(record("pass", None, scope="system"), _noted("unchecked", A))
    assert run.of({A: 1}) == {A: _named(seq)}


def test_a_later_finding_on_no_part_leaves_what_is_shown_today() -> None:
    run = Run()
    run.accepted("s1", 1, {A: 1})
    run.integration(record("fail", None, scope="system"))
    assert run.of({A: 1}) == {}


def test_a_later_follow_up_does_not_hide_what_the_same_module_s_earlier_call_found() -> None:
    """Nothing says the part was checked again, and it has not changed since the finding."""
    run = Run(mode="observe")
    run.accepted("s1", 1, {A: 1})
    found = run.accepted("s2", 1, {B: 2}, record("fail", A))
    run.accepted("s2", 2, {B: 3})
    assert run.of({A: 1, B: 3})[A] == _named(found)
    run = Run(mode="on")
    run.accepted("s1", 1, {A: 1})
    found = run.accepted("s2", 1, {B: 2}, record("pass", None), _noted("warn", A))
    run.accepted("s2", 2, {B: 3})
    assert run.of({A: 1, B: 3})[A] == _named(found)


@pytest.mark.parametrize("outcome", ["fail", "warn"])
def test_a_finding_of_another_module_s_attempt_that_was_never_merged_is_doubt(outcome: str) -> None:
    """It may be about the value already accepted, and the log does not say."""
    run = Run(mode="on")
    seq = run.accepted("s1", 1, {A: 1, B: 2})
    run.session("s2", 1)
    record_ = record("fail", A) if outcome == "fail" else _noted("warn", A)
    run.judged("s2", 1, record("pass", None), record_)
    assert run.of({A: 1, B: 2}) == {B: _together(seq)}
    run.accepted("s3", 1, {})
    assert run.of({A: 1, B: 2}) == {B: _together(seq)}, "another module's merge settles nothing"
    run.accepted("s2", 2, {})
    assert run.of({A: 1, B: 2}) == {A: _together(seq), B: _together(seq)}, "its own does"


def test_a_never_merged_finding_does_not_take_a_graver_record_off_the_part() -> None:
    run = Run()
    seq = run.accepted("s1", 1, {A: 1}, record("fail", A))
    run.session("s2", 1)
    run.judged("s2", 1, record("pass", None), _noted("warn", A))
    assert run.of({A: 1}) == {A: _named(seq)}
    run = Run()
    run.accepted("s1", 1, {A: 1}, record("pass", None), _noted("warn", A))
    run.refused("s2", 1, A)
    assert run.of({A: 1}) == {}, "a lighter record does not cover the failure"


def test_a_never_merged_finding_from_before_the_part_was_written_is_not_of_it() -> None:
    run = Run(mode="on")
    run.refused("s2", 1, A)
    seq = run.accepted("s1", 1, {A: 1})
    assert run.of({A: 1}) == {A: _together(seq)}


def test_a_never_merged_finding_on_a_later_design_leaves_an_older_revision_alone() -> None:
    run = Run(mode="on")
    seq = run.accepted("s1", 1, {A: 1})
    run.accepted("s3", 1, {B: 2})
    run.refused("s2", 1, A)
    assert run.of({A: 1}) == {A: _together(seq)}
    assert A not in run.of({A: 1, B: 2})


# -- a finding about several parts ----------------------------------------------------------------

VOLT = NumericOutput(value=1, unit="V")
INPUT = LawInput(
    node_id=A, name="voltage", declared=VOLT, canonical=VOLT, source="s", written_by="w"
)
#: One finding per form that can list a part beside the one it names, each listing A.
LISTING: dict[str, tuple[int, CheckDetails]] = {
    "units": (
        1,
        UnitDetails(expression=f"voltage({B}) == 2 * voltage({A})", left_unit="V", right_unit="A"),
    ),
    "equilibrium": (
        3,
        EquilibriumDetails(
            solved=(),
            declared=(ReactionValue(support=A, force=VOLT, moment=None),),
            residual_force=None,
            residual_moment=None,
            solver="s",
        ),
    ),
    "power": (4, PowerDetails(deficit=VOLT, contributing=(B, A))),
    "conservation": (
        5,
        ConservationDetails(imbalance=VOLT, terms=(Term(node_id=A, name="voltage", value=VOLT),)),
    ),
    "propagation": (7, PropagationDetails(unwritten=(f"{B}->{A}",))),
    "laws": (
        8,
        LawDetails(
            law_id="l",
            statement="s",
            source="s",
            law_status="block",
            expression="e",
            inputs=(INPUT,),
            left=VOLT,
            right=VOLT,
            comparator="<=",
            tolerance="inequality",
            residual=VOLT,
            allowance=None,
            laws_sha256="d" * 64,
            evaluated=1,
        ),
    ),
    "timing": (
        9,
        TimingDetails(
            rule="update_fits_period",
            statement="s",
            source="s",
            expression="e",
            inputs=(INPUT,),
            left=VOLT,
            right=VOLT,
            excess=VOLT,
            evaluated=1,
        ),
    ),
}


def _listing(name: str, outcome: str = "fail") -> CheckRecord:
    """A finding that names the driver and lists the battery."""
    number, details = LISTING[name]
    return CheckRecord(
        **{
            **dict(record("fail", B, scope="system")),
            "check": number,
            "name": name,
            "outcome": outcome,
            "blocking": outcome == "fail",
            "details": details,
        }
    )


@pytest.mark.parametrize("name", sorted(LISTING))
@pytest.mark.parametrize("outcome", ["fail", "warn"])
def test_a_part_a_later_finding_lists_is_not_said_to_have_nothing_found_on_it(
    name: str, outcome: str
) -> None:
    run = Run()
    seq = run.accepted("s1", 1, {A: 1, B: 2, "electrical.fuse": 3})
    run.integration(_listing(name, outcome))
    found = run.of({A: 1, B: 2, "electrical.fuse": 3})
    assert found == {B: _named(run.lines[-1].seq), "electrical.fuse": _together(seq)}


def test_a_part_its_own_call_s_warning_lists_is_left_out_and_a_record_that_names_it_is_shown() -> (
    None
):
    run = Run()
    run.accepted("s1", 1, {A: 1}, record("pass", None), _listing("power", "warn"))
    assert run.of({A: 1}) == {}
    run = Run()
    seq = run.accepted("s1", 1, {A: 1}, record("fail", A), _listing("power", "warn"))
    assert run.of({A: 1}) == {A: _named(seq)}


# -- the call is not known, or not to be told apart ------------------------------------------------


@pytest.mark.parametrize("missing", ["no gate line", "gate off", "no write line", "another node"])
def test_a_part_whose_call_or_writer_the_log_does_not_name_is_left_out(missing: str) -> None:
    run = Run(mode="on")
    run.refused("s1", 1, A)
    run.session("s1", 2)
    if missing == "gate off":
        run.lines.append(
            GateSkipped(
                **{**run.env(), "gate_mode": "off"},
                subtask_id="s1",
                attempt=2,
                reason="gate_mode=off",
            )
        )
    elif missing != "no gate line":
        run.judged("s1", 2)
    if missing != "no write line":
        run.wrote("s1", 2, B if missing == "another node" else A, 1)
    run.merge("s1", 2)
    assert run.of({A: 1}) == {}


def test_two_calls_of_one_attempt_with_nothing_between_them_are_not_told_apart() -> None:
    run = Run()
    run.session("s1", 1)
    run.judged("s1", 1)
    run.judged("s1", 1)
    run.wrote("s1", 1, A, 1)
    run.merge("s1", 1)
    assert run.of({A: 1}) == {}


def test_two_writes_of_one_revision_are_not_told_apart() -> None:
    run = Run()
    run.accepted("s1", 1, {A: 1})
    run.accepted("s2", 1, {A: 1})
    assert run.of({A: 1}) == {}


@pytest.mark.parametrize("how", ["resumed", "returned"])
def test_an_attempt_gated_again_is_judged_by_the_call_it_was_merged_on(how: str) -> None:
    run = Run()
    run.session("s1", 1)
    run.judged("s1", 1, record("fail", A))
    if how == "resumed":
        run.resumed("s1", 1)
    else:
        run.lines.append(AttemptReturned(**run.env(), subtask_id="s1", attempt=1, item_id="i"))
    seq = run.judged("s1", 1)
    run.wrote("s1", 1, A, 1)
    run.merge("s1", 1)
    run.lines.append(Resumed(**run.env(), subtask_id="s1", attempt=1, point="diff"))
    assert run.of({A: 1}) == {A: _together(seq)}


def test_a_part_written_before_a_stop_and_gated_again_after_it_is_left_out() -> None:
    """The write was made on one call and the merge on another: which one judged it is open."""
    run = Run()
    run.session("s1", 1)
    run.judged("s1", 1, record("fail", A))
    run.wrote("s1", 1, A, 1)
    run.resumed("s1", 1)
    seq = run.judged("s1", 1)
    run.wrote("s1", 1, B, 2)
    run.merge("s1", 1)
    assert run.of({A: 1, B: 2}) == {B: _together(seq)}


def test_a_part_is_left_out_where_a_later_merge_s_call_is_in_doubt() -> None:
    """That call may have found something on the part; a merge before the part's own did not."""

    def doubtful(run: Run, subtask: str, revision: int) -> None:
        run.session(subtask, 1)
        run.judged(subtask, 1, record("pass", None), _noted("warn", A))
        run.judged(subtask, 1)
        run.wrote(subtask, 1, B, revision)
        run.merge(subtask, 1)

    run = Run()
    run.accepted("s1", 1, {A: 1})
    doubtful(run, "s2", 2)
    assert run.of({A: 1, B: 2}) == {}
    assert set(run.of({A: 1})) == {A}, "the design before that merge"
    run = Run()
    doubtful(run, "s2", 1)
    seq = run.accepted("s1", 1, {A: 2})
    assert run.of({A: 2, B: 1}) == {A: _together(seq)}


# -- logs already on record -----------------------------------------------------------------


@pytest.mark.parametrize("path", RECORDED, ids=lambda p: f"{p.parent.name}-{p.stem}"[:60])
def test_a_recorded_log_is_read_and_a_part_it_judges_has_its_merged_attempt_s_call(
    path: Path,
) -> None:
    """Also the logs from before a write carried the journal's fingerprint."""
    events = parse_events(path.read_bytes(), log=path.name)
    writes = {e.node_id: e for e in events if isinstance(e, WriteDone)}
    design = {node: e.revision for node, e in writes.items()}
    found = node_gates(events, design, max(design.values(), default=0))
    merged = {(e.subtask_id, e.attempt) for e in events if isinstance(e, Merged)}
    gated = {(e.subtask_id, e.attempt): e.seq for e in events if isinstance(e, GateRan)}
    want = {
        node: _together(gated[e.subtask_id, e.attempt])
        for node, e in writes.items()
        if (e.subtask_id, e.attempt) in merged and (e.subtask_id, e.attempt) in gated
    }
    assert found == want, "no recorded log's call names a part it wrote"


def test_the_recorded_logs_hold_parts_to_judge() -> None:
    assert len(RECORDED) > 10
    judged = [
        e
        for path in RECORDED
        for e in parse_events(path.read_bytes(), log=path.name)
        if isinstance(e, WriteDone)
    ]
    assert judged, "a survey of logs with no write proves nothing"
    assert any(e.journal_sha256 is None for e in judged), "one from before the fingerprint"
