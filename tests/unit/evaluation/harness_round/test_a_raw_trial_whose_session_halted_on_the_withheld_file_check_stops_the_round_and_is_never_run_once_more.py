"""A raw trial whose session halted on the withheld-file check stops the round, never run again.

A session's own sentinel halts when a file beneath a root it is withheld has a second name,
changed, or cannot be checked: the second name is one the file can be read by. The raw arm's
record says whether that check halted the session (``withheld_halt``). Such a trial was scored
and counted as any other; and where the machine ended the session it was given one more go.

It is now the round's stop, of the same standing as a held-out canary a killed session showed or
a file with a name outside the trial's place: named on the ledger before anything else is read
of the session, the trial moved as any stopped trial is, nothing after it run, the entry refused
on every resume and never run once more as a new round. A person looks before anything else
runs: the trial's record of work is kept however its move and the check after it read, so every
other start on the store is refused until a person has removed the trial and its record. Where
what halted the check lies in the store, the round's own check after the move finds it too; the
ledger still names this stop alone, and so does the round, so a person removing the cause does
not let a resume settle it. The store's words over the record of work lead out as they say:
resumed first, the entry refused, the trial and its record removed by hand, and the store and the
round's later pair are free. A session a kill left whose hook log holds the check's line is
stopped the same, instead of run again.

A record that says no halt is read as before; one that holds no such field cannot say, and is
excluded as a possible exposure, never run once more. A killed session whose hook log holds
refusals of any other kind is read as before. The round's own check after a trial's move
(``withheld_file_unsure``) is another thing and has rows of its own.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from round_rig import PRICES, Rig, StandInArm, make_rig, setup_for
from test_a_file_in_a_raw_trial_s_place_with_a_name_outside_it_is_never_removed_and_stops_the_round import (  # noqa: E501
    _left,
    _removed_by_a_person,
    _stops,
)
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _baseline,
    _first_place,
    _next_place,
    _score,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    WiredThenKilled,
    _cell_runs,
    _held_out,
    _ledger,
    _visible_place,
)
from test_no_raw_trial_is_given_a_second_session_once_its_score_is_written import (
    _superseded_and_its_re_run,
    _two_places,
)
from test_the_words_over_a_baseline_round_s_record_of_work_lead_out_of_every_stop import (
    _words,
)

from physgate.evaluation.baseline.cli import replaced_run
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits, RunSet, run_baseline
from physgate.evaluation.harness_round import RoundError
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms.raw import RawSetup
from physgate.evaluation.tiers.store import PLACE, WORKING, role_root
from physgate.evaluation.tiers.task import Task
from physgate.hooks import withheld
from physgate.hooks.state import LOG_NAME

#: The record's field, the stop's name and the exclusion's: one word.
HALT = "withheld_halt"
#: What ``SaysOfTheHalt`` is told for a record written without the field.
NO_FIELD = "no such field"
API_ERROR = {"is_error": True, "terminal_reason": "api_error", "api_error_status": 529}
#: What the sentinel's withheld-file check logs when it finds something, and what the hook
#: runtime logs for the refusal that follows.
FOUND = {"hook": "sentinel", "event": "SessionStart", "decision": "withheld", "paths": ["a"]}
REFUSED = {"hook": "sentinel", "event": "SessionStart", "decision": "refuse", "reason": "halted"}


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _hook_log(work: Path, *lines: dict[str, Any]) -> None:
    state = work / "session" / "state"
    state.mkdir(parents=True, exist_ok=True)
    (state / LOG_NAME).write_text("".join(json.dumps(line) + "\n" for line in lines))


@dataclass
class SaysOfTheHalt(StandInArm):
    """The stand-in arm, its record holding ``withheld_halt`` as the raw arm writes it.

    ``says``: per call (from 1), what the record says, or :data:`NO_FIELD` for a record that holds
    no such field; a call not named writes what the stand-in writes (no halt). A record that says
    ``True`` comes with the hook log a halted session leaves.
    """

    says: dict[int, Any] = field(default_factory=dict)

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        record = super().__call__(task, setup, work, cap=cap, harness=harness)
        n = len(self.calls)
        if n in self.says:
            if self.says[n] == NO_FIELD:
                record.pop(HALT, None)
            else:
                record[HALT] = self.says[n]
            kept = work if harness is None else harness
            (kept / "raw.json").write_text(json.dumps(record))
            if self.says[n] is True:
                _hook_log(work, FOUND, REFUSED)
        return record


def _raw(rig: Rig, runs: RunSet, arm: Callable[..., dict[str, Any]], **how: Any) -> Any:  # noqa: ANN401
    """The raw round's record, or what it stopped or waited with."""
    try:
        return run_baseline(
            store=rig.made.store,
            role="control",
            version=rig.made.version,
            runs=runs,
            out=how.pop("out", rig.root / "raw"),
            setup_for=setup_for,
            score=_score,
            prices=load_price_sheet(PRICES),
            arm=arm,
            sleep=lambda _s: None,
            **how,
        )
    except (BaselineError, RoundWaits) as exc:
        return exc


def _why(outcome: Any) -> Any:  # noqa: ANN401
    """What a round stopped for, or what it came to instead."""
    if isinstance(outcome, BaselineError):
        return outcome.context.get("refused_because")
    return outcome


def _trial_lines(rig: Rig) -> list[dict[str, Any]]:
    """Every raw trial's line the round recorded, protected or visible."""
    found = [*_baseline(rig).glob("*/trials.jsonl"), *(rig.root / "raw").glob("trials.jsonl")]
    return [json.loads(x) for path in found for x in path.read_text().splitlines()]


def _records_of_work(rig: Rig) -> list[str]:
    root = role_root(rig.made.store, "control")
    return sorted(p.name for p in root.iterdir() if p.name.endswith(WORKING))


def test_a_trial_whose_session_halted_stops_the_round_and_is_never_run_once_more(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = SaysOfTheHalt(says={1: True})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, "a trial whose session halted on the withheld check was counted"
    assert raw.context["session_started"] == "true"
    # Said without a path or a task.
    assert str(rig.root) not in str(raw) and arm.calls[0][0] not in str(raw)
    assert _stops(rig) == [HALT]
    (stop,) = [x for x in _ledger(rig) if x["kind"] == "stopped"]
    assert stop == {"kind": "stopped", "index": 0, "session": 1, "because": HALT}
    # Never scored, never a line of the round's records, no record of the round.
    assert _trial_lines(rig) == []
    assert not any(x["kind"] in ("moving", "recorded") for x in _ledger(rig))
    assert not list(_baseline(rig).glob("*/*/harness/score.json"))
    assert not (rig.root / "raw" / "baseline.json").exists()
    # Moved as any stopped trial is, its record kept as the session left it. The store reads
    # clean (the cause lay in the session's own reach), and still a person looks first: the
    # record of work is kept, so another round's start is refused.
    (trial,) = [p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}")]
    assert json.loads((trial / "harness" / "raw.json").read_bytes())[HALT] is True
    assert withheld.survey_found(_held_out(rig))[1] == [], "the row planted something"
    assert _left(rig) == []
    assert len(_records_of_work(rig)) == 1, "a halted trial's record of work was removed"
    after = _next_place(rig)
    assert isinstance(after, RoundError) and after.context["refused_because"] == "work_left"
    # A resume refuses the entry, and gives it no second session.
    for _ in range(2):
        again = _raw(rig, runs, arm, resume=True)
        assert _why(again) == "entry_stopped", again
        assert again.context["because"] == HALT
    assert len(arm.calls) == 1
    # And it is never run once more as a new round: refused while its record of work is there,
    # and refused once a person has removed it, since it may be an exposure.
    once = _raw(rig, runs, StandInArm(), out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert _why(once) == "work_left", once
    _removed_by_a_person(rig)
    once = _raw(rig, runs, StandInArm(), out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert isinstance(once, BaselineError), "a trial that may have read a withheld file ran again"
    assert (once.context["refused_because"], once.context["why"]) == (
        "rerun_refused",
        "stop_not_rerun",
    )


def test_it_is_not_run_once_more_after_its_harness_trial_was_run_once_more_either(
    rig: Rig,
) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    first = _raw(rig, earlier_runs, SaysOfTheHalt(says={1: True}))
    assert _why(first) == HALT, first
    _removed_by_a_person(rig)
    arm = StandInArm()
    again = _raw(
        rig,
        RunSet.model_validate_json(one.read_bytes()),
        arm,
        out=rig.root / "again",
        rerun_of=rig.root / "raw",
        replaces=replaced_run(one),
    )
    assert isinstance(again, BaselineError), "the trial was given to the raw arm once more"
    assert (_why(again), again.context.get("why")) == ("rerun_refused", "stop_not_rerun")
    assert arm.calls == []


@pytest.mark.parametrize("says", [None, 1, "no"])
def test_a_record_that_holds_the_field_and_does_not_say_no_halt_stops_the_round_too(
    rig: Rig,
    says: Any,  # noqa: ANN401
) -> None:
    runs = _first_place(rig)
    arm = SaysOfTheHalt(says={1: says})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, "a record that cannot say there was no halt was counted"
    assert _stops(rig) == [HALT] and _trial_lines(rig) == []


@pytest.mark.parametrize("ended", ["the machine", "the usage limit", "a refused credential"])
def test_a_halted_session_the_machine_also_ended_is_stopped_before_anything_else_is_read(
    rig: Rig, ended: str
) -> None:
    runs = _first_place(rig)
    ends: dict[str, dict[str, Any]] = {
        "the machine": {"ended": {1: API_ERROR, 2: API_ERROR}},
        "the usage limit": {"limited": {1: 1794572400}},
        "a refused credential": {"refused": {1}},
    }
    arm = SaysOfTheHalt(says={1: True, 2: True}, **ends[ended])
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, RoundWaits), f"the round waits to run the session again: {raw!r}"
    assert len(arm.calls) == 1, "a session that halted on the withheld check was run once more"
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [HALT]
    assert [
        x["kind"] for x in _ledger(rig) if x["kind"] in ("machine", "limit", "credential")
    ] == []


def test_nothing_after_the_halted_trial_runs(rig: Rig) -> None:
    _visible_place(rig, 0)
    status, summary = _visible_place(rig, 1)
    assert status == "done", summary
    runs = _cell_runs(rig)
    assert len(runs.trials) == 2
    arm = SaysOfTheHalt(says={1: True})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, "the round went on past a session that halted on the withheld check"
    assert len(arm.calls) == 1, "a later trial ran"
    assert _stops(rig) == [HALT]
    assert _trial_lines(rig) == []
    # Nor on a resume: the round stands stopped on its first entry.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT
    assert len(arm.calls) == 1


def _a_second_name_in_the_store(rig: Rig) -> tuple[Path, Callable[[Path, Path], None]]:
    """What a session leaves, and the second name it makes, which a person removes."""
    root = Path(_held_out(rig)[0])
    elsewhere = rig.root / "elsewhere.json"

    def second_name(_work: Path, _harness: Path) -> None:
        # A file beneath a held-out root of the store with a second name outside it: what every
        # session's start check halts on, this one's and each after it.
        root.mkdir(parents=True, exist_ok=True)
        (root / "held.json").write_text("{}\n")
        os.link(root / "held.json", elsewhere)

    return elsewhere, second_name


def test_where_the_cause_lies_in_the_store_the_first_trial_stops_the_round_under_this_stop_alone(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    elsewhere, second_name = _a_second_name_in_the_store(rig)
    arm = SaysOfTheHalt(says={1: True, 2: True}, left=second_name)
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError), "the round went on over a store that halts sessions"
    assert withheld.survey_found(_held_out(rig))[1] != [], "the row planted nothing"
    # The round says the stop that stands, so the words a person reads lead the right way out;
    # what the check after the move found is said beside it.
    assert _why(raw) == HALT, raw
    assert raw.context.get("after_move") == "withheld_file_unsure", raw.context
    # The round's own check after the move finds the cause too; the ledger names the session's
    # halt, first and alone, and the record of work is kept: nothing starts on the store.
    assert _stops(rig) == [HALT]
    assert len(_records_of_work(rig)) == 1
    after = _next_place(rig)
    assert isinstance(after, RoundError) and after.context["refused_because"] == "work_left"
    assert len(arm.calls) == 1
    # A person removes the cause: the resume still refuses the entry, with no second session.
    elsewhere.unlink()
    assert withheld.survey_found(_held_out(rig))[1] == []
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert again.context["because"] == HALT
    assert _stops(rig) == [HALT]
    assert len(arm.calls) == 1 and _trial_lines(rig) == []


def test_the_store_s_words_over_its_record_of_work_lead_out_of_this_stop_and_free_the_later_pair(
    rig: Rig,
) -> None:
    whole, later = _two_places(rig)
    elsewhere, second_name = _a_second_name_in_the_store(rig)
    arm = SaysOfTheHalt(says={1: True, 2: True}, left=second_name)
    assert _why(_raw(rig, whole, arm)) == HALT
    assert _stops(rig) == [HALT]
    assert len(_records_of_work(rig)) == 1
    # Another start on the later pair is told: the cause removed and the round resumed first; a
    # person removes the trial and its record where that resume refuses the entry.
    _words(rig, later)
    # As told: the cause removed and the round resumed. The resume refuses the entry and leaves
    # the record, so the removal by hand is the way out here.
    elsewhere.unlink()
    again = _raw(rig, whole, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(_records_of_work(rig)) == 1, "the refusal removed the record of work"
    _removed_by_a_person(rig)
    assert _records_of_work(rig) == []
    # The store is free, and the round's later pair is taken by another round: run, not refused.
    other = StandInArm()
    taken = _raw(rig, later, other, out=rig.root / "other")
    assert not isinstance(taken, BaseException), getattr(taken, "context", taken)
    assert len(other.calls) == 1 and len(arm.calls) == 1
    assert _stops(rig) == [HALT]


def test_where_the_store_reads_clean_a_person_still_looks_before_the_later_pair_runs(
    rig: Rig,
) -> None:
    whole, later = _two_places(rig)
    # The cause lay in the session's own reach: its hook log says it halted, and the store
    # reads clean once the trial is moved.
    arm = SaysOfTheHalt(says={1: True})
    assert _why(_raw(rig, whole, arm)) == HALT
    assert withheld.survey_found(_held_out(rig))[1] == [], "the row planted something"
    assert _left(rig) == [] and len(_records_of_work(rig)) == 1
    # Another round's start on the later pair is refused: the record of work is there.
    other = StandInArm()
    refused = _raw(rig, later, other, out=rig.root / "other")
    assert _why(refused) == "work_left", getattr(refused, "context", refused)
    assert other.calls == []
    # The same round's resume is refused the entry, and takes no later pair either.
    again = _raw(rig, whole, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(arm.calls) == 1 and len(_records_of_work(rig)) == 1
    # Once a person has removed the record, the later pair is free for another round.
    _removed_by_a_person(rig)
    taken = _raw(rig, later, other, out=rig.root / "other-after")
    assert not isinstance(taken, BaseException), getattr(taken, "context", taken)
    assert len(other.calls) == 1 and len(arm.calls) == 1
    assert _stops(rig) == [HALT]


def test_a_killed_session_whose_sentinel_halted_stops_its_resume_and_is_not_run_again(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    _hook_log(trial / PLACE, FOUND, REFUSED)
    raw = _raw(rig, runs, arm, resume=True)
    assert len(arm.calls) == 1, "a session that halted on the withheld check was run again"
    assert _why(raw) == HALT, raw
    assert raw.context["session_started"] == "true"
    assert _stops(rig) == [HALT]
    # The stop first: a kill between the two lines leaves an entry that is stopped.
    assert [x["kind"] for x in _ledger(rig) if x["kind"] in ("killed", "stopped")] == [
        "stopped",
        "killed",
    ]
    # Kept where a finished trial lies, its hook log with it.
    (kept,) = [p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}")]
    assert (kept / PLACE / "session" / "state" / LOG_NAME).is_file()
    assert _left(rig) == []
    # Its record of work is kept: nothing starts on the store until a person has looked.
    assert len(_records_of_work(rig)) == 1, "a halted trial's record of work was removed"
    after = _next_place(rig)
    assert isinstance(after, RoundError) and after.context["refused_because"] == "work_left"
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT
    assert len(arm.calls) == 1


def test_a_killed_session_whose_halt_s_cause_lies_in_the_store_is_named_by_the_halt(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    _hook_log(trial / PLACE, FOUND, REFUSED)
    _elsewhere, second_name = _a_second_name_in_the_store(rig)
    second_name(trial / PLACE, trial)
    raw = _raw(rig, runs, arm, resume=True)
    assert len(arm.calls) == 1, "a session that halted on the withheld check was run again"
    # The check after the move finds the cause too; the round names the stop that stands.
    assert _why(raw) == HALT, raw
    assert raw.context.get("after_move") == "withheld_file_unsure", raw.context
    assert _stops(rig) == [HALT]
    assert len(_records_of_work(rig)) == 1


def test_a_killed_session_refused_for_anything_else_is_run_again_as_before(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    put_back = {"hook": "sentinel", "event": "PostToolUse", "decision": "put back", "paths": ["a"]}
    _hook_log(trial / PLACE, put_back, REFUSED)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError | RoundWaits), getattr(raw, "context", raw)
    assert len(arm.calls) == 2
    assert _stops(rig) == []
    assert [line.get("outcome") for line in _trial_lines(rig)] == ["pass"]


def test_a_record_that_says_no_halt_is_counted_as_before(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = SaysOfTheHalt(says={1: False})
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, BaselineError | RoundWaits), getattr(raw, "context", raw)
    assert _stops(rig) == []
    assert [line.get("outcome") for line in _trial_lines(rig)] == ["pass"]
    (trial,) = [p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}")]
    assert json.loads((trial / "harness" / "raw.json").read_bytes())[HALT] is False
    assert _records_of_work(rig) == []


def test_a_record_that_holds_no_such_field_is_excluded_as_a_possible_exposure(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = SaysOfTheHalt(says={1: NO_FIELD})
    raw = _raw(rig, runs, arm)
    # The round goes on as over any excluded trial: no stop, the record of work gone.
    assert not isinstance(raw, BaselineError | RoundWaits), getattr(raw, "context", raw)
    assert _stops(rig) == [] and _records_of_work(rig) == []
    (trial,) = [p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}")]
    assert HALT not in json.loads((trial / "harness" / "raw.json").read_bytes())
    # Not counted: excluded under the field's own name, as a record missing any other field the
    # raw arm always writes is excluded under that field's.
    lines = _trial_lines(rig)
    assert [line.get("outcome") for line in lines] != ["pass"], "a record that cannot say counted"
    assert len(lines) == 1, lines
    assert str(lines[0].get("reason", "")).startswith(f"{HALT}: the record does not say"), lines
    assert len(arm.calls) == 1
    # And it is never run once more: what it may have been is an exposure.
    once = _raw(rig, runs, StandInArm(), out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert isinstance(once, BaselineError), "a trial that cannot say whether it halted ran again"
    assert (once.context["refused_because"], once.context["why"]) == (
        "rerun_refused",
        "excluded_exposure",
    )
