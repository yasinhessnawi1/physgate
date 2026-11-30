"""What a round could not find out is never read as what a session did.

Four places where the round said more than it knew:

- **a survey that could not be taken.** After a kill the round takes the withheld-file survey
  for the session it left. Where that could not be done (the harness run's record unreadable
  for a moment, a root not listable) it kept "cannot say" for good, and a clean killed trial
  was stopped as an exposure and never run again. "Could not be taken" is not "found
  something": the start is refused under a name of its own, nothing is written, and the next
  start takes the survey again. Only a survey that was taken and found something is a halt;
- **"marked", for another record's line.** The register's scan counts every finding it makes,
  the withheld baseline records among them. The round asks about one record, and says the
  version is marked only where the register holds that record's own line;
- **the words over a mark that failed.** They said the version "is marked only while the trial
  lies where it is" and to run ``tiers scan-exposures``. A visible trial, or one still in the
  work root, is read by no scan unless it is named; the words now say what is true wherever
  the trial lies, and name the two commands that record it;
- **an entry stopped for an error, renamed the halt by a later start.** An entry under an
  ``error`` stop may be run once more. A later start that raised early took a fresh survey and
  named the halt for whatever had come to stand in the store since. The halt is now named
  there only by what the entry's own session left: its record, its hook log.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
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
    _first_place,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    WiredThenKilled,
    _held_out,
    _ledger,
)
from test_a_raw_trial_whose_session_halted_on_the_withheld_file_check_stops_the_round_and_is_never_run_once_more import (  # noqa: E501
    FOUND,
    HALT,
    REFUSED,
    _hook_log,
    _raw,
    _trial_lines,
    _why,
)
from test_a_session_that_halted_on_the_withheld_file_check_is_never_given_a_second_session_whatever_else_went_wrong import (  # noqa: E501
    ErrsAfterItsSession,
    HaltedAndShown,
    _kept_trials,
    _marks,
    _runs_at,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.runner import BaselineError
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE
from physgate.hooks import withheld

NOT_SURVEYED = "left_survey_not_taken"


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _kinds(rig: Rig) -> list[str]:
    return [x["kind"] for x in _ledger(rig) if "index" in x]


def _killed_clean(rig: Rig) -> tuple[Any, WiredThenKilled]:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    return runs, arm


# ------------------------------------------------------- a survey that could not be taken


def test_a_killed_clean_session_whose_run_record_could_not_be_read_once_is_run_again(
    rig: Rig,
) -> None:
    runs, arm = _killed_clean(rig)
    run_json = Path(runs.trials[0].run_dir) / "run.json"
    mode = run_json.stat().st_mode
    run_json.chmod(0)
    try:
        first = _raw(rig, runs, arm, resume=True)
    finally:
        run_json.chmod(mode)
    assert isinstance(first, BaselineError), first
    assert _kinds(rig) == ["started"], "something was kept of a survey that was never taken"
    # Readable again, and the store clean: the survey is taken now, and the entry runs.
    again = _raw(rig, runs, arm, resume=True)
    assert not isinstance(again, BaselineError), f"a clean killed trial was lost: {again!r}"
    assert _stops(rig) == [] and len(arm.calls) == 2
    assert len(_trial_lines(rig)) == 1 and "reason" not in _trial_lines(rig)[0]


def test_the_refusal_names_no_exposure_and_asks_for_nothing_to_be_removed(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed_clean(rig)

    def unlistable(*_a: Any, **_k: Any) -> tuple[str, ...]:  # noqa: ANN401
        raise OSError("a held-out root cannot be listed")

    monkeypatch.setattr(runner, "held_out_but", unlistable, raising=False)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == NOT_SURVEYED, raw
    assert raw.context.get("error") == "OSError", raw.context
    words = " ".join(str(raw).split())
    assert "Nothing is removed" in words and "the survey is taken then" in words, words
    assert str(rig.root) not in words


def test_a_survey_that_cannot_be_taken_where_the_entry_is_settled_refuses_and_names_nothing(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed_clean(rig)
    real = withheld.survey_found
    asked: list[str] = []

    def survey(roots: Any, *a: Any, **k: Any) -> Any:  # noqa: ANN401
        import sys

        # The survey is taken by one helper for every caller: the caller asked for is its own.
        caller = sys._getframe(2).f_code.co_name
        asked.append(caller)
        if caller == "_left_halted":
            raise OSError("a held-out root cannot be listed now")
        return real(roots, *a, **k)

    monkeypatch.setattr(withheld, "survey_found", survey)
    raw = _raw(rig, runs, arm, resume=True)
    assert "_left_halted" in asked, "the row never reached the survey of the settling"
    assert _why(raw) == NOT_SURVEYED, raw
    assert _stops(rig) == [] and "killed" not in _kinds(rig)
    monkeypatch.undo()
    again = _raw(rig, runs, arm, resume=True)
    assert not isinstance(again, BaselineError), f"a clean killed trial was lost: {again!r}"
    assert len(arm.calls) == 2


def test_a_line_kept_of_a_survey_that_was_never_taken_is_passed_over(rig: Rig) -> None:
    runs, arm = _killed_clean(rig)
    # As a round before this rule kept it: a line with no count.
    ledger = rig.root / "raw" / "ledger.jsonl"
    line = {"kind": "left_surveyed", "index": 0, "session": 1, "found": None}
    with ledger.open("a") as out:
        out.write(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n")
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), f"a clean killed trial was lost: {raw!r}"
    assert _stops(rig) == [] and len(arm.calls) == 2


def test_a_survey_that_was_taken_and_found_something_is_the_halt_as_before(rig: Rig) -> None:
    runs, arm = _killed_clean(rig)
    planted = Path(_held_out(rig)[0]) / "left-beneath-a-held-out-root"
    planted.parent.mkdir(parents=True, exist_ok=True)
    planted.symlink_to(rig.root)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == HALT, raw
    assert [x["found"] for x in _ledger(rig) if x["kind"] == "left_surveyed"] == [1]
    planted.unlink()
    # The count kept is trusted at every later start, whatever is removed since.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and len(arm.calls) == 1, again


# --------------------------------------------------- "marked", for another record's line


def test_a_line_the_register_holds_for_another_record_is_not_this_record_s_mark(
    rig: Rig, tmp_path: Path
) -> None:
    runs = _runs_at(rig, "protected")
    raw = _raw(rig, runs, HaltedAndShown(says={1: True}))
    assert _why(raw) == HALT and len(_marks(rig)) == 1, raw
    held: Any = SimpleNamespace(store=rig.made.store, role="control")
    # A record that names no version of the store, asked about alone.
    other = tmp_path / "another-trial" / "harness"
    other.mkdir(parents=True)
    (other / "raw.json").write_text(
        json.dumps({"held_out_seen": False, "held_out_sha256": ["0" * 64]})
    )
    assert runner._marked_in_the_register(held, other).refused == "names_no_version"
    # A harness directory that is not there.
    gone = tmp_path / "not-there" / "harness"
    assert runner._marked_in_the_register(held, gone).refused == "names_no_version"
    # And this record's own line, where the register holds it, is its mark.
    (kept,) = _kept_trials(rig)
    assert runner._marked_in_the_register(held, kept / "harness").refused is None


# --------------------------------------------------- the words over a mark that failed


@pytest.mark.parametrize("place", ["protected", "visible"])
def test_the_words_over_a_failed_mark_are_true_wherever_the_trial_lies(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    runs = _runs_at(rig, place)

    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the disk is full")

    monkeypatch.setattr(exposure, "scan_exposures", fails)
    raw = _raw(rig, runs, HaltedAndShown(says={1: True}))
    monkeypatch.undo()
    assert _why(raw) == HALT and _marks(rig) == [], raw
    words = " ".join(str(raw).split())
    assert "is marked only while the trial lies where it is" not in words, words
    assert "nothing can be relied on to mark the version yet" in words, words
    assert "`tiers scan-exposures --roots`" in words and "`tiers mark-exposed`" in words, words
    # No promise of a retry: a start is refused before the entry once the version reads exposed.
    assert "Each later start" not in words, words
    # What the words name does record it, for a trial no other scan reads.
    (kept,) = _kept_trials(rig)
    report = exposure.scan_exposures(rig.made.store, "control", (kept / "harness",))
    assert report.added >= 1 and ("raw_record", rig.made.version) in _marks(rig)


# ------------------------------------ an entry stopped for an error, and a later start


def _stopped_on_an_error(rig: Rig) -> tuple[Any, ErrsAfterItsSession]:
    runs = _first_place(rig)
    arm = ErrsAfterItsSession(log=(REFUSED,), facts=True)
    first = _raw(rig, runs, arm)
    assert _why(first) == "error" and _stops(rig) == ["error"], first
    return runs, arm


def _a_later_start_raises_early(
    rig: Rig,
    runs: Any,
    arm: Any,
    monkeypatch: pytest.MonkeyPatch,  # noqa: ANN401
) -> Any:  # noqa: ANN401
    def errs(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise RuntimeError("the binary could not be measured")

    with monkeypatch.context() as patch:
        patch.setattr(runner, "measure", errs)
        return _raw(rig, runs, arm, resume=True)


def test_an_entry_stopped_for_an_error_is_not_renamed_for_what_came_to_stand_since(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _stopped_on_an_error(rig)
    planted = Path(_held_out(rig)[0]) / "left-later"
    planted.parent.mkdir(parents=True, exist_ok=True)
    planted.symlink_to(rig.root)
    again = _a_later_start_raises_early(rig, runs, arm, monkeypatch)
    assert _why(again) == "error", again
    assert _stops(rig) == ["error"], "an entry stopped for an error was renamed the halt"
    planted.unlink()
    _removed_by_a_person(rig)
    once = _raw(rig, runs, StandInArm(), out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert _why(once) != "stop_not_rerun", "the once-more an error has a right to was refused"


def test_an_entry_stopped_for_an_error_is_renamed_where_its_own_session_s_log_says_it_halted(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _stopped_on_an_error(rig)
    (trial,) = _left(rig)
    _hook_log(trial / PLACE, FOUND, REFUSED)
    again = _a_later_start_raises_early(rig, runs, arm, monkeypatch)
    assert _why(again) == HALT, again
    assert _stops(rig) == ["error", HALT]
