"""A session that halted on the withheld-file check gets no second session, whatever else failed.

A raw session whose sentinel halted on the withheld-file check stops its round and is never run
again. These rows hold that where a second thing went wrong beside the halt:

- **it also showed a held-out canary.** The register marks a version from a raw record by a
  fresh scan of the record where it lies, so the mark went with the trial once a person removed
  it. The round now records the scan itself, in the register, once the stop is named and
  before anything is asked of a person; a mark that fails in any way leaves the stop standing
  and is named beside it, and each later start of the round makes it again; the canary is
  named on the ledger beside the halt; and the stop's words say what is removed (the record of
  work) and what is not (the trial);
- **its runner was killed and the cause arose after its last hook.** No check after the stop ran
  for it, so its hook log holds no line. The resume takes the withheld-file survey itself, over
  the roots the session held, before it decides the session's standing;
- **the arm raised after the session ran.** The stop is named for the halt, never ``error``,
  which a trial is run once more for;
- **the runner was killed again while it read the killed session.** The halt's stop line is
  written before the ``killed`` line, so no kill between the two leaves an entry that reads as
  one to run again;
- **its hook log is there and cannot be read.** That is not "no halt": the record cannot say.

A session that did not halt is read as before in each of these: rows beside each say so.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from round_rig import Rig, StandInArm, make_rig
from test_a_file_in_a_raw_trial_s_place_with_a_name_outside_it_is_never_removed_and_stops_the_round import (  # noqa: E501
    _left,
    _removed_by_a_person,
    _stops,
)
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _baseline,
    _first_place,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    WiredThenKilled,
    _cell_runs,
    _held_out,
    _ledger,
    _visible_place,
)
from test_a_raw_trial_whose_session_halted_on_the_withheld_file_check_stops_the_round_and_is_never_run_once_more import (  # noqa: E501
    FOUND,
    HALT,
    REFUSED,
    SaysOfTheHalt,
    _a_second_name_in_the_store,
    _hook_log,
    _raw,
    _records_of_work,
    _trial_lines,
    _why,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.runner import BaselineError, RunSet, Stopped
from physgate.evaluation.per_role.arms import raw as raw_arm
from physgate.evaluation.per_role.arms.raw import RawArmError, RawSetup
from physgate.evaluation.per_role.assemble import raw_exclusion
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE
from physgate.evaluation.tiers.task import Task
from physgate.hooks.state import LOG_NAME

SEEN = "held_out_seen"
#: A process that has ended: no such pid runs, and no process runs in its group.
FACTS = {"pid": 2**22 + 7, "started": "Thu Jan  1 00:00:00 1970", "session_id": "s-1"}


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _kinds(rig: Rig) -> list[tuple[str, Any]]:
    return [(x["kind"], x.get("because")) for x in _ledger(rig) if "index" in x]


def _marks(rig: Rig) -> list[tuple[str, str]]:
    """Every exposure line the register itself holds: its source and its version."""
    lines = exposure.register_lines(rig.made.store, "control")
    return [(x.source, x.version) for x in lines if x.kind == "exposure"]


def _marked_now(rig: Rig) -> frozenset[str]:
    return frozenset(exposure.exposure_sources(rig.made.store, "control"))


def _kept_trials(rig: Rig) -> list[Path]:
    """Every raw trial's directory moved out of the work root, protected or visible."""
    found = [*_baseline(rig).glob("*/*/harness"), *(rig.root / "raw").glob("work/*/harness")]
    return [p.parent for p in found]


def _runs_at(rig: Rig, place: str) -> RunSet:
    if place == "protected":
        return _first_place(rig)
    _visible_place(rig, 0)
    return _cell_runs(rig)


@dataclass
class HaltedAndShown(SaysOfTheHalt):
    """A session that halted, whose record also says a held-out canary showed in its stream."""

    shown: set[int] = field(default_factory=lambda: {1})

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        record = super().__call__(task, setup, work, cap=cap, harness=harness)
        if len(self.calls) in self.shown:
            record[SEEN] = True
            kept = work if harness is None else harness
            (kept / "raw.json").write_text(json.dumps(record))
        return record


# ------------------------------------------------------- it also showed a held-out canary


@pytest.mark.parametrize("place", ["protected", "visible"])
def test_a_halted_session_that_showed_a_canary_is_marked_in_the_register_before_a_person_is_asked(
    rig: Rig, place: str
) -> None:
    runs = _runs_at(rig, place)
    assert _marks(rig) == []
    raw = _raw(rig, runs, HaltedAndShown(says={1: True}))
    assert _why(raw) == HALT, raw
    # The register's own line, written by the round: no later scan and no kept file is needed.
    assert _marks(rig) == [("raw_record", rig.made.version)], "the round wrote no mark of its own"
    assert raw.context.get(SEEN) == "true", raw.context
    assert raw.context.get("version_marked") == "true", raw.context
    # A person removes the trial and its record of work, whatever the words say.
    (kept,) = _kept_trials(rig)
    shutil.rmtree(kept)
    _removed_by_a_person(rig)
    assert rig.made.version in _marked_now(rig), "the version reads unexposed once the trial went"


def test_the_canary_is_named_on_the_ledger_beside_the_halt(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = HaltedAndShown(says={1: True})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [SEEN, HALT]
    assert len(_records_of_work(rig)) == 1
    # The version reads exposed from here on: no round is held to it, this one's resume included.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "version_exposed" and len(arm.calls) == 1, again
    assert _trial_lines(rig) == []


def test_a_halted_session_that_showed_no_canary_writes_nothing_to_the_register(rig: Rig) -> None:
    runs = _first_place(rig)
    raw = _raw(rig, runs, SaysOfTheHalt(says={1: True}))
    assert _why(raw) == HALT, raw
    assert _marks(rig) == [] and _marked_now(rig) == frozenset()
    assert _stops(rig) == [HALT]
    assert SEEN not in raw.context and "version_marked" not in raw.context


def test_the_mark_is_written_where_the_trial_is_never_moved_out_of_the_work_root(rig: Rig) -> None:
    runs = _first_place(rig)
    root = Path(_held_out(rig)[0])

    def linked_in(work: Path, _harness: Path) -> None:
        # The halt's own cause: a held-out file with a second name in the session's place.
        root.mkdir(parents=True, exist_ok=True)
        (root / "held.json").write_text("{}\n")
        (work / "worktree").mkdir(exist_ok=True)
        os.link(root / "held.json", work / "worktree" / "mine.json")

    raw = _raw(rig, runs, HaltedAndShown(says={1: True}, left=linked_in))
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [SEEN, HALT, "name_outside_the_place"]
    assert len(_left(rig)) == 1, "the trial was moved with a name outside its place"
    assert _marks(rig) == [("raw_record", rig.made.version)]
    # Here only the trial's removal frees the store; the mark does not go with it.
    _removed_by_a_person(rig)
    assert _left(rig) == [] and rig.made.version in _marked_now(rig)


def test_a_kill_between_the_halt_s_stop_and_its_mark_is_made_good_by_the_next_start(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = HaltedAndShown(says={1: True})
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("because") == HALT:
            raise Killed  # the runner dies as soon as the halt's line reached the disk

    monkeypatch.setattr(runner.Ledger, "add", add)
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    # The stop is named first, so the kill left it standing; the trial lies in the work root.
    assert _stops(rig) == [SEEN, HALT] and len(_left(rig)) == 1
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError) and len(arm.calls) == 1, again
    assert _marks(rig) == [("raw_record", rig.made.version)], "the next start wrote no mark"
    # Here only the trial's removal frees the store; the mark does not go with it.
    _removed_by_a_person(rig)
    assert rig.made.version in _marked_now(rig)


def test_a_kill_between_the_canary_s_stop_and_the_halt_s_still_owes_the_mark(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = HaltedAndShown(says={1: True})
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("because") == SEEN:
            raise Killed  # the runner dies between the two stop lines

    monkeypatch.setattr(runner.Ledger, "add", add)
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    assert _stops(rig) == [SEEN] and len(_left(rig)) == 1
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError) and len(arm.calls) == 1, again
    assert _marks(rig) == [("raw_record", rig.made.version)], "the next start wrote no mark"
    _removed_by_a_person(rig)
    assert rig.made.version in _marked_now(rig)


def test_a_mark_that_fails_at_every_start_is_named_on_the_ledger_once(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = HaltedAndShown(says={1: True})
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("because") == HALT:
            raise Killed

    monkeypatch.setattr(runner.Ledger, "add", add)
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    monkeypatch.setattr(runner.Ledger, "add", real_add)

    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the disk is full")

    monkeypatch.setattr(exposure, "scan_exposures", fails)
    for _ in range(2):
        again = _raw(rig, runs, arm, resume=True)
        assert _why(again) == "entry_stopped", again
    assert _stops(rig) == [SEEN, HALT, "version_not_marked"]
    assert len(arm.calls) == 1


def test_the_halt_s_stop_is_named_before_the_mark_is_tried(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    seen_at_the_mark: list[list[str]] = []
    real = exposure.scan_exposures

    def scan(*a: Any, **k: Any) -> Any:  # noqa: ANN401
        seen_at_the_mark.append(_stops(rig))
        return real(*a, **k)

    monkeypatch.setattr(exposure, "scan_exposures", scan)
    raw = _raw(rig, runs, HaltedAndShown(says={1: True}))
    assert _why(raw) == HALT, raw
    assert seen_at_the_mark == [[SEEN, HALT]], "the mark was tried before the stop was named"


@pytest.mark.parametrize("failure", [OSError("the disk is full"), RuntimeError("anything else")])
def test_a_mark_that_fails_in_any_way_leaves_the_stop_standing_and_is_named_beside_it(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    runs = _first_place(rig)

    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise failure

    monkeypatch.setattr(exposure, "scan_exposures", fails)
    arm = HaltedAndShown(says={1: True})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [SEEN, HALT, "version_not_marked"]
    assert raw.context.get("version_marked") == "false", raw.context
    assert raw.context.get("mark_refused") == type(failure).__name__, raw.context
    assert "did not reach the register" in " ".join(str(raw).split())
    # No second session by any way: not by a resume, not once more as a new round.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) in ("entry_stopped", "version_exposed"), again
    monkeypatch.undo()
    for kept in _kept_trials(rig):
        shutil.rmtree(kept)
    _removed_by_a_person(rig)
    other = StandInArm()
    once = _raw(rig, runs, other, out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert isinstance(once, BaselineError), once
    assert other.calls == [] and len(arm.calls) == 1
    assert _trial_lines(rig) == []


def test_a_register_that_refuses_the_mark_does_not_cost_the_halt(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)

    def refuses(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise exposure.ExposureError("the register refuses", refused_because="register_unreadable")

    monkeypatch.setattr(exposure, "scan_exposures", refuses)
    arm = HaltedAndShown(says={1: True})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [SEEN, HALT, "version_not_marked"]
    assert raw.context.get("version_marked") == "false", raw.context
    assert raw.context.get("mark_refused") == "register_unreadable", raw.context
    assert len(_records_of_work(rig)) == 1 and len(arm.calls) == 1


def test_a_scan_that_names_no_version_is_not_said_to_have_marked_one(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    nothing = exposure.ScanReport(0, 0, (), ())
    monkeypatch.setattr(exposure, "scan_exposures", lambda *_a, **_k: nothing)
    raw = _raw(rig, runs, HaltedAndShown(says={1: True}))
    assert _why(raw) == HALT, raw
    assert raw.context.get("version_marked") == "false", raw.context
    assert raw.context.get("mark_refused") == "names_no_version", raw.context


@dataclass
class HaltedAndNotLookedAt(SaysOfTheHalt):
    """A session that halted, whose record says no canary was looked for (``null``)."""

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        record = super().__call__(task, setup, work, cap=cap, harness=harness)
        record[SEEN] = None
        kept = work if harness is None else harness
        (kept / "raw.json").write_text(json.dumps(record))
        return record


def test_a_halted_session_no_canary_was_looked_for_is_scanned_and_named_for_the_halt_alone(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    raw = _raw(rig, runs, HaltedAndNotLookedAt(says={1: True}))
    assert _why(raw) == HALT, raw
    # Nobody looked, on a protected task: an exposure of unknown extent, as the register reads it.
    assert _marks(rig) == [("raw_record_unchecked", rig.made.version)]
    # Nothing is said to have showed: the ledger and the round name the halt alone.
    assert _stops(rig) == [HALT]
    assert SEEN not in raw.context


def test_an_error_in_a_halted_trial_s_move_adds_no_second_stop(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)

    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the move failed in a way of its own")

    monkeypatch.setattr(runner, "_finish", fails)
    arm = SaysOfTheHalt(says={1: True})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [HALT], "an entry stopped for the halt was given a second stop"
    monkeypatch.undo()
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(arm.calls) == 1


@pytest.mark.parametrize("shown", [False, True])
def test_the_halt_s_words_say_scan_first_and_remove_the_record_of_work_never_the_trial(
    rig: Rig, shown: bool
) -> None:
    runs = _first_place(rig)
    arm = HaltedAndShown(says={1: True}) if shown else SaysOfTheHalt(says={1: True})
    words = " ".join(str(_raw(rig, runs, arm)).split())
    assert "removed the trial" not in words, words
    assert "`tiers scan-exposures` is run first" in words, words
    assert "only the trial's record of work is removed" in words, words
    assert "the trial itself is kept where it lies" in words, words
    assert ("a held-out canary showed in its stream" in words) is shown, words


# ------------------------------- its runner was killed, the cause arose after its last hook


def test_a_killed_session_with_the_cause_standing_and_no_line_in_its_log_is_not_run_again(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    elsewhere, second_name = _a_second_name_in_the_store(rig)
    second_name(trial / PLACE, trial)
    assert not (trial / PLACE / "session" / "state" / LOG_NAME).exists()
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [HALT], "the stop is one a resume settles"
    assert len(_records_of_work(rig)) == 1
    # A person removes the cause and resumes, as the words over a settled stop would ask.
    elsewhere.unlink()
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(arm.calls) == 1, "a session that may have read a held-out file was run again"
    assert _trial_lines(rig) == []


def test_a_survey_that_cannot_be_taken_is_no_clean_survey_and_no_finding(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)

    def unlistable(*_a: Any, **_k: Any) -> tuple[str, ...]:  # noqa: ANN401
        raise RawArmError("a held-out root cannot be listed", place="somewhere")

    monkeypatch.setattr(runner, "held_out_but", unlistable, raising=False)
    for _ in range(2):
        raw = _raw(rig, runs, arm, resume=True)
        # No clean survey: the session is not run again. No finding: nothing is named.
        assert _why(raw) == "left_survey_not_taken", raw
        assert _stops(rig) == [] and len(arm.calls) == 1


def test_a_survey_that_could_not_be_taken_at_the_first_resume_is_taken_again_at_the_next(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    real, calls = raw_arm.held_out_but, []

    def unlistable_once(*a: Any, **k: Any) -> tuple[str, ...]:  # noqa: ANN401
        calls.append(a)
        if len(calls) == 1:
            raise RawArmError("a held-out root cannot be listed", place="somewhere")
        return real(*a, **k)

    monkeypatch.setattr(runner, "held_out_but", unlistable_once, raising=False)
    raw = _raw(rig, runs, arm, resume=True)
    # "Could not be taken" is kept as nothing: no line, no stop, and no second session yet.
    assert _why(raw) == "left_survey_not_taken", raw
    assert [x for x in _ledger(rig) if x["kind"] == "left_surveyed"] == []
    assert _stops(rig) == [] and len(arm.calls) == 1
    # The next start takes it again; it reads clean, and the killed session's entry runs.
    again = _raw(rig, runs, arm, resume=True)
    assert not isinstance(again, BaselineError), again.context
    assert _stops(rig) == [] and len(arm.calls) == 2


def test_an_arm_error_after_a_session_whose_survey_cannot_be_taken_is_an_error_as_it_is(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)

    def unlistable(*_a: Any, **_k: Any) -> tuple[str, ...]:  # noqa: ANN401
        raise RawArmError("a held-out root cannot be listed", place="somewhere")

    monkeypatch.setattr(runner, "held_out_but", unlistable, raising=False)
    first = _raw(rig, runs, ErrsAfterItsSession(facts=True))
    # A survey that could not be taken is no finding about the session: the error stands.
    assert _why(first) == "error", first
    assert _stops(rig) == ["error"]


def test_the_survey_kept_at_the_first_resume_holds_through_an_error_once_the_cause_is_removed(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    elsewhere, second_name = _a_second_name_in_the_store(rig)
    second_name(trial / PLACE, trial)

    def dies(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise Killed

    # The first resume is killed before it settles the entry: only its survey is kept.
    monkeypatch.setattr(runner, "_settled", dies)
    with pytest.raises(Killed):
        _raw(rig, runs, arm, resume=True)
    assert [x.get("found") for x in _ledger(rig) if x["kind"] == "left_surveyed"] == [1]
    assert _stops(rig) == []
    elsewhere.unlink()  # a person removes the cause

    def errs(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise RuntimeError("something else went wrong as the entry was settled")

    monkeypatch.setattr(runner, "_settled", errs)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [HALT], "the stop was named for the error, which is run once more"
    monkeypatch.undo()
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(arm.calls) == 1


@dataclass
class KilledBeforeItRan(StandInArm):
    """Killed once its place was made and before its session was spawned: no process facts."""

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        if self.calls:
            return super().__call__(task, setup, work, cap=cap, harness=harness)
        self.calls.append((task.id, cap, work))
        (work / "session").mkdir(parents=True)
        raise Killed


def test_a_session_killed_before_it_ran_is_run_again_once_the_store_reads_clean_as_before(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = KilledBeforeItRan()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    elsewhere, second_name = _a_second_name_in_the_store(rig)
    second_name(trial / PLACE, trial)
    raw = _raw(rig, runs, arm, resume=True)
    # It ran nothing, so the second name is not its own: the check after its move, as before.
    assert _why(raw) == "withheld_file_unsure", raw
    assert _stops(rig) == ["withheld_file_unsure"]
    elsewhere.unlink()
    again = _raw(rig, runs, arm, resume=True)
    assert not isinstance(again, Exception), again
    assert len(arm.calls) == 2 and [x["outcome"] for x in _trial_lines(rig)] == ["pass"]


def test_a_killed_session_with_nothing_found_is_run_again_as_before(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, Exception), raw
    assert _stops(rig) == [] and len(arm.calls) == 2
    assert [x["outcome"] for x in _trial_lines(rig)] == ["pass"]


@dataclass
class WiredThenSignalled(WiredThenKilled):
    """Ended by a stop signal while its first session runs, as a terminal closed ends it."""

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        try:
            return super().__call__(task, setup, work, cap=cap, harness=harness)
        except Killed:
            raise Stopped(signal.SIGTERM) from None


def test_a_session_a_stop_signal_ended_is_read_as_a_killed_one_is(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = WiredThenSignalled()
    with pytest.raises(Stopped):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    _elsewhere, second_name = _a_second_name_in_the_store(rig)
    second_name(trial / PLACE, trial)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [HALT] and len(arm.calls) == 1


# ------------------------------------------------- the arm raised after the session ran


@dataclass
class ErrsAfterItsSession(StandInArm):
    """The arm raises once its session has run, before it writes its record.

    ``log``: the hook log the session left; ``facts``: it left its process facts; ``left``:
    what else it left.
    """

    log: tuple[dict[str, Any], ...] = ()
    facts: bool = False

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        if len(self.calls) >= 1:
            return super().__call__(task, setup, work, cap=cap, harness=harness)
        super().__call__(task, setup, work, cap=cap, harness=harness)
        kept = work if harness is None else harness
        (kept / "raw.json").unlink()
        if self.log:
            _hook_log(work, *self.log)
        if self.facts:
            (work / "session" / "process.json").write_text(json.dumps(FACTS))
        raise RawArmError("the tool environment changed while the session ran", work=str(work))


def _once_more(rig: Rig, runs: RunSet, arm: Callable[..., dict[str, Any]]) -> Any:  # noqa: ANN401
    return _raw(rig, runs, arm, out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")


def test_an_arm_error_after_a_halted_session_is_named_for_the_halt_and_gets_no_once_more(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = ErrsAfterItsSession(log=(FOUND, REFUSED))
    first = _raw(rig, runs, arm)
    assert _why(first) == HALT, first
    assert first.context["session_started"] == "true"
    assert _stops(rig) == [HALT], "the stop was named for the error, which is run once more"
    # Left where it ran, with its record of work, as an error leaves it.
    assert len(_left(rig)) == 1 and len(_records_of_work(rig)) == 1
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    _removed_by_a_person(rig)
    other = StandInArm()
    once = _once_more(rig, runs, other)
    assert _why(once) == "rerun_refused", once
    assert other.calls == [] and len(arm.calls) == 1
    assert _trial_lines(rig) == []


def test_an_arm_error_after_a_session_whose_cause_still_stands_is_named_for_the_halt_too(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    _elsewhere, second_name = _a_second_name_in_the_store(rig)
    arm = ErrsAfterItsSession(facts=True, left=second_name)
    first = _raw(rig, runs, arm)
    assert _why(first) == HALT, first
    assert _stops(rig) == [HALT] and len(arm.calls) == 1


def test_an_arm_error_after_a_session_whose_log_cannot_be_read_is_named_for_the_halt_too(
    rig: Rig,
) -> None:
    runs = _first_place(rig)

    def a_directory_for_a_log(work: Path, _harness: Path) -> None:
        (work / "session" / "state" / LOG_NAME).mkdir(parents=True)

    first = _raw(rig, runs, ErrsAfterItsSession(left=a_directory_for_a_log))
    assert _why(first) == HALT, first
    assert _stops(rig) == [HALT]


def test_an_error_after_a_record_that_says_the_session_halted_is_named_for_the_halt(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)

    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the ledger's disk is full")

    # The record says so and the hook log holds no line of it; the error comes before any stop.
    monkeypatch.setattr(runner, "_mark_what_showed", fails, raising=False)
    monkeypatch.setattr(runner, "_moved_with_its_record", fails)
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        if line.get("kind") == "stopped" and "error" not in line:
            raise OSError("the ledger's disk is full")
        real_add(self, line)

    monkeypatch.setattr(runner.Ledger, "add", add)
    arm = SaysOfTheHalt(says={1: None})
    first = _raw(rig, runs, arm)
    assert _why(first) == HALT, first
    assert _stops(rig) == [HALT], "the stop was named for the error, which is run once more"
    monkeypatch.undo()
    _removed_by_a_person(rig)
    other = StandInArm()
    once = _once_more(rig, runs, other)
    assert _why(once) == "rerun_refused" and other.calls == [], once


@pytest.mark.parametrize("facts", [False, True])
def test_an_arm_error_after_a_session_that_did_not_halt_is_an_error_run_once_more_as_before(
    rig: Rig, facts: bool
) -> None:
    runs = _first_place(rig)
    arm = ErrsAfterItsSession(log=(REFUSED,), facts=facts)
    first = _raw(rig, runs, arm)
    assert _why(first) == "error", first
    assert _stops(rig) == ["error"]
    _removed_by_a_person(rig)
    other = StandInArm()
    once = _once_more(rig, runs, other)
    assert not isinstance(once, Exception), once
    assert len(other.calls) == 1


def test_an_arm_that_refuses_before_it_makes_anything_is_an_error_as_before(rig: Rig) -> None:
    runs = _first_place(rig)
    _elsewhere, second_name = _a_second_name_in_the_store(rig)
    second_name(rig.root, rig.root)
    # No session ran and nothing of one was made, so nothing found in the store is its own.
    arm = StandInArm(raises={1: RawArmError("the session could not be set up")})
    first = _raw(rig, runs, arm)
    assert _why(first) == "error", first
    assert _stops(rig) == ["error"]


# ------------------------------------- the runner was killed again as it read the session


def _halted_and_killed(rig: Rig) -> tuple[RunSet, WiredThenKilled]:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    _hook_log(trial / PLACE, FOUND, REFUSED)
    return runs, arm


@pytest.mark.parametrize("after", ["killed", "stopped"])
def test_a_kill_between_the_kill_path_s_lines_does_not_lose_the_halt(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, after: str
) -> None:
    runs, arm = _halted_and_killed(rig)
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("kind") == after:
            raise Killed  # the runner dies right after this line reached the disk

    monkeypatch.setattr(runner.Ledger, "add", add)
    with pytest.raises(Killed):
        _raw(rig, runs, arm, resume=True)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    assert HALT in _stops(rig), f"the kill left no stop on the ledger: {_kinds(rig)}"
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(arm.calls) == 1, "a halted session was run again after a second kill"
    assert _trial_lines(rig) == []
    assert len(_records_of_work(rig)) == 1


def test_the_halt_s_stop_is_on_the_ledger_before_the_killed_line(rig: Rig) -> None:
    runs, arm = _halted_and_killed(rig)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == HALT, raw
    assert [x for x in _kinds(rig) if x[0] in ("killed", "stopped")] == [
        ("stopped", HALT),
        ("killed", None),
    ]


# --------------------------------------------- its hook log is there and cannot be read


def _a_log_with_a_second_name(state: Path) -> None:
    (state / LOG_NAME).write_text(json.dumps(FOUND) + "\n")
    os.link(state / LOG_NAME, state.parent / "another-name")


def _a_directory(state: Path) -> None:
    (state / LOG_NAME).mkdir()


def _a_link(state: Path) -> None:
    (state.parent / "real-log").write_text(json.dumps(FOUND) + "\n")
    (state / LOG_NAME).symlink_to(state.parent / "real-log")


def _a_fifo(state: Path) -> None:
    os.mkfifo(state / LOG_NAME)


UNREADABLE = [_a_log_with_a_second_name, _a_directory, _a_link, _a_fifo]


@pytest.mark.parametrize("made", UNREADABLE, ids=lambda f: f.__name__.strip("_"))
def test_a_hook_log_that_is_there_and_cannot_be_read_does_not_say_no_halt(
    tmp_path: Path, made: Callable[[Path], None]
) -> None:
    state = tmp_path / "session" / "state"
    state.mkdir(parents=True)
    made(state)
    assert raw_arm.withheld_halt(state) is None


def test_a_state_directory_that_is_a_link_does_not_say_no_halt(tmp_path: Path) -> None:
    real = tmp_path / "real-state"
    real.mkdir()
    (real / LOG_NAME).write_text(json.dumps(FOUND) + "\n")
    (tmp_path / "state").symlink_to(real)
    assert raw_arm.withheld_halt(tmp_path / "state") is None


def test_a_hook_log_that_is_not_there_says_no_halt_as_a_clean_session_s_does(
    tmp_path: Path,
) -> None:
    # A clean session's hooks log nothing, so its state directory holds no log at all.
    (tmp_path / "state").mkdir()
    assert raw_arm.withheld_halt(tmp_path / "state") is False
    assert raw_arm.withheld_halt(tmp_path / "no-state-at-all") is False
    (tmp_path / "state" / LOG_NAME).write_text(json.dumps(REFUSED) + "\nnot a record\n")
    assert raw_arm.withheld_halt(tmp_path / "state") is False


def test_a_record_that_cannot_say_is_excluded_in_a_missing_field_s_words(rig: Rig) -> None:
    runs = _first_place(rig)
    assert not isinstance(_raw(rig, runs, StandInArm()), Exception)
    (kept,) = _kept_trials(rig)
    record = json.loads((kept / "harness" / "raw.json").read_text())
    stream = kept / PLACE / "session" / "stdout.jsonl"
    task = _task_of(rig, record)
    assert raw_exclusion(record, stream, task) is None
    without = {k: v for k, v in record.items() if k != HALT}
    missing = raw_exclusion(without, stream, task)
    assert missing is not None and missing.startswith("withheld_halt: the record does not say")
    assert raw_exclusion({**record, HALT: None}, stream, task) == missing


def _task_of(rig: Rig, record: dict[str, Any]) -> Task:
    for tasks in rig.made.tasks.values():
        for task in tasks:
            if task.id == record["task"]:
                return task
    raise AssertionError("the record names no task of the store")


def test_a_killed_session_whose_hook_log_cannot_be_read_is_not_run_again(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    (trial / PLACE / "session" / "state" / LOG_NAME).mkdir(parents=True)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == HALT, raw
    assert _stops(rig) == [HALT] and len(arm.calls) == 1
    assert len(_records_of_work(rig)) == 1
