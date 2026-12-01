"""An error never hides what a session showed, and what could not be surveyed is no finding.

Six places where a raw round, under an error or after a kill, said less or more than it knew:

- **a record that lies with the trial is read under an error.** A session ends, its record says
  a held-out canary showed, and the round dies before it names the stop (or the stop's own line
  cannot be written). A later start that raises early found a record, read nothing of it, and
  named an ``error``, which a trial is run once more for: a second session for one that had
  seen held-out material. The record is read there as a finished session's is: one that says
  a canary showed, or cannot say none did, is the canary's stop and the mark. One that cannot
  be read names no error at all: the start is refused for the record, and it is read again;
- **a root that cannot be surveyed is a survey not taken.** The withheld-file survey names what
  it could not open, list or check among its findings, which is right for a session's own
  check. Read after a session, it stopped a clean killed trial for good as a possible exposure
  where a root had no permission for a moment. Only what was found is a finding; a real
  finding beside something unreadable is still the halt;
- **an error whose session's survey could not be taken owes it.** The error stood and its once
  more was free, with no survey ever taken. The stop now says the survey is owed, the once more
  is refused until the round's own resume has taken it, and what the resume finds is the halt;
- **a canary's stop is not held up by a survey that fails after it.** On the kill path the stop
  was named, then the survey's refusal was what the start said, with no mark made;
- **a session a stop was named for before it was cleared is cleared.** A start that raised
  early named a stop for a killed session; every later start was refused at that stop or before
  it, so the clearing a killed session gets never ran: the credential's files, the sentinel's
  record of the protected paths and the streams as written stayed in the place a person keeps;
- **the words over a mark that failed say one thing about what is removed.** They said to
  remove the record of work, and that nothing is removed until the register holds the line.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from round_rig import Rig, StandInArm, make_rig
from test_a_canary_in_any_raw_session_s_stream_stops_the_round_and_the_round_itself_marks_the_version import (  # noqa: E501
    ErrsAfterItsSession as ErrsAfterShowing,
)
from test_a_canary_in_any_raw_session_s_stream_stops_the_round_and_the_round_itself_marks_the_version import (  # noqa: E501
    KilledShowing,
    Shows,
    _canary,
    _dies,
    _kept_trials,
    _killed,
    _kinds,
    _marks,
    _raw,
    _runs_at,
)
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
    _trial_lines,
    _why,
)
from test_a_session_that_halted_on_the_withheld_file_check_is_never_given_a_second_session_whatever_else_went_wrong import (  # noqa: E501
    ErrsAfterItsSession,
    HaltedAndShown,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.runner import BaselineError
from physgate.evaluation.per_role.arms.raw import RawArmError, clean_left_session
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE
from physgate.hooks import withheld
from physgate.orchestrator.credentials import KEY_FILE, LOGIN_FILE
from physgate.orchestrator.dispatch import read_shown

SEEN = "held_out_seen"
HALT = "withheld_halt"
NOT_SURVEYED = "left_survey_not_taken"
PLACES = ["protected", "visible"]
#: The stand-in setup's credential, as a session might have written it into its own stream.
SECRET = "not-a-token"


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _bad_setup(_config: Any, _role: Any) -> Any:  # noqa: ANN401
    raise RuntimeError("the setup failed in a way of its own")


def _once_more(rig: Rig, runs: Any) -> tuple[Any, StandInArm]:  # noqa: ANN401
    other = StandInArm()
    once = _raw(rig, runs, other, out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    return once, other


def _lines(rig: Rig, kind: str) -> list[dict[str, Any]]:
    return [x for x in _ledger(rig) if x["kind"] == kind]


def _ended_and_the_round_died_before_it_read_the_record(
    rig: Rig, place: str, arm: Any, monkeypatch: pytest.MonkeyPatch
) -> Any:  # noqa: ANN401
    """A session that ended and left its record; the round killed before it named anything."""
    runs = _runs_at(rig, place)

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(runner, "_after_session", dies)
        assert _dies(rig, runs, arm)
    assert _kinds(rig) == [("started", None)]
    return runs


def _record(rig: Rig) -> Path:
    (record,) = rig.made.store.glob("**/harness/raw.json")
    return record


# ------------------------------------------------ a record that lies there is read under an error


@pytest.mark.parametrize("place", PLACES)
def test_a_record_that_says_a_canary_showed_is_the_canary_s_stop_under_an_early_error(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    arm = Shows(shows={1: _canary(rig)})
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, place, arm, monkeypatch)
    assert json.loads(_record(rig).read_text())[SEEN] is True
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == SEEN, f"an error was named over a record that says a canary showed: {raw!r}"
    assert _stops(rig) == [SEEN]
    assert _marks(rig) == [("raw_record", rig.made.version)]
    assert raw.context.get("version_marked") == "true", raw.context
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a session that showed a canary was run once more"
    assert other.calls == [] and len(arm.calls) == 1


@pytest.mark.parametrize("place", PLACES)
def test_the_canary_s_own_stop_line_failing_once_does_not_turn_it_into_an_error(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    runs = _runs_at(rig, place)
    arm = Shows(shows={1: _canary(rig)})
    real_add = runner.Ledger.add
    failed: list[int] = []

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        if line.get("because") == SEEN and not failed:
            failed.append(1)
            raise OSError(28, "No space left on device")
        real_add(self, line)

    with monkeypatch.context() as patch:
        patch.setattr(runner.Ledger, "add", add)
        raw = _raw(rig, runs, arm)
    assert failed, "the row never failed the stop's line"
    assert _why(raw) == SEEN, f"the canary was named an error: {raw!r}"
    assert _stops(rig) == [SEEN] and _marks(rig) == [("raw_record", rig.made.version)]
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [], once


@pytest.mark.parametrize("said", ["no such field", "yes", 1])
def test_a_record_that_cannot_say_none_showed_is_the_canary_s_stop_under_an_error_too(
    rig: Rig,
    monkeypatch: pytest.MonkeyPatch,
    said: Any,  # noqa: ANN401
) -> None:
    arm = Shows(says={1: said})
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, "visible", arm, monkeypatch)
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == SEEN, raw
    assert _stops(rig) == [SEEN]


def test_an_entry_already_stopped_for_an_error_is_renamed_by_its_own_record_at_a_later_error(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm = Shows(shows={1: _canary(rig)})
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, "visible", arm, monkeypatch)
    # As a round before this rule left it: an error named over a record nobody read.
    line = {"kind": "stopped", "index": 0, "session": 1, "because": "error", "error": "X"}
    with (rig.root / "raw" / "ledger.jsonl").open("a") as out:
        out.write(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n")
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == SEEN, raw
    assert _stops(rig) == ["error", SEEN]
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [], once


@pytest.mark.parametrize("place", PLACES)
def test_a_record_that_cannot_be_read_under_an_error_names_no_error_and_gets_no_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    arm = Shows(shows={1: _canary(rig)})
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, place, arm, monkeypatch)
    record = _record(rig)
    whole = record.read_text()
    record.write_text(whole[: len(whole) // 2])  # a write cut short
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == "record_unread", f"an error was named over an unread record: {raw!r}"
    assert raw.context.get("entry") == "0" and raw.context.get("session_started") == "true"
    assert raw.__cause__ is None and raw.__suppress_context__, "the error that came was chained"
    assert _stops(rig) == [], "a stop was named over a record nobody could read"
    assert str(rig.root) not in str(raw)
    # Whole again: the same early error now reads it, and it says a canary showed.
    record.write_text(whole)
    again = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(again) == SEEN and _stops(rig) == [SEEN], again
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [], once


def test_a_record_that_is_no_record_under_an_error_chains_nothing_of_the_error_that_came(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Whole JSON that is no record is refused by a plain raise, made while the error that came
    # is being handled: without care that error, which may name the task, rides on the refusal.
    arm = StandInArm()
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, "protected", arm, monkeypatch)
    _record(rig).write_text("[]")
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == "record_unread", raw
    assert raw.__cause__ is None and raw.__suppress_context__, "the error that came was chained"
    assert "the setup failed" not in str(raw)


def test_an_unread_record_gives_no_once_more_while_it_stays_unread(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm = Shows(shows={1: _canary(rig)})
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, "visible", arm, monkeypatch)
    _record(rig).write_text("{")
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == "record_unread", raw
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a trial whose record nobody read was run once more"
    assert other.calls == [] and len(arm.calls) == 1


@pytest.mark.parametrize("says", [False, None])
def test_a_record_that_says_none_showed_leaves_an_early_error_as_it_was(
    rig: Rig,
    monkeypatch: pytest.MonkeyPatch,
    says: Any,  # noqa: ANN401
) -> None:
    arm = Shows(says={1: says})
    runs = _ended_and_the_round_died_before_it_read_the_record(rig, "visible", arm, monkeypatch)
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == "error", raw
    assert _stops(rig) == ["error"] and _marks(rig) == []
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), once
    assert len(other.calls) == 1, "the once more an error has a right to was not given"


# ----------------------------------------------- a root that cannot be surveyed is not a finding


@contextmanager
def _closed(path: Path) -> Iterator[None]:
    """``path`` with no permission at all, for as long as the body runs."""
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def _a_root(rig: Rig) -> Path:
    root = Path(_held_out(rig)[0])
    root.mkdir(parents=True, exist_ok=True)
    return root


def _killed_clean(rig: Rig) -> tuple[Any, WiredThenKilled]:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    return runs, arm


def _resumed(rig: Rig, runs: Any, arm: Any) -> Any:  # noqa: ANN401
    try:
        return _raw(rig, runs, arm, resume=True)
    except Exception as exc:  # noqa: BLE001 - whatever the start ended in is what the row reads
        return exc


@pytest.mark.parametrize("where", ["the_root", "a_directory_beneath_it"])
def test_a_held_out_root_that_cannot_be_opened_at_the_first_resume_is_a_survey_not_taken(
    rig: Rig, where: str
) -> None:
    runs, arm = _killed_clean(rig)
    closed = _a_root(rig)
    if where == "a_directory_beneath_it":
        closed = closed / "closed-for-a-moment"
        closed.mkdir()
    with _closed(closed):
        first = _resumed(rig, runs, arm)
    assert _why(first) == NOT_SURVEYED, f"what could not be opened was read as found: {first!r}"
    assert first.context.get("error") == "RootUnsurveyed", first.context
    assert _lines(rig, "left_surveyed") == [], "a count was kept of a survey that was not taken"
    assert _stops(rig) == [] and len(arm.calls) == 1
    assert str(rig.root) not in str(first)
    if where == "a_directory_beneath_it":
        closed.rmdir()
    # Readable again, the store clean: the survey is taken now, and the clean trial is run.
    again = _raw(rig, runs, arm, resume=True)
    assert not isinstance(again, BaselineError), f"a clean killed trial was lost: {again!r}"
    assert _stops(rig) == [] and len(arm.calls) == 2
    assert [x["outcome"] for x in _trial_lines(rig)] == ["pass"]


def test_a_real_finding_beside_what_could_not_be_opened_is_still_the_halt(rig: Rig) -> None:
    runs, arm = _killed_clean(rig)
    root = _a_root(rig)
    (root / "left-beneath-a-held-out-root").symlink_to(rig.root)
    closed = root / "closed-for-a-moment"
    closed.mkdir()
    with _closed(closed):
        first = _resumed(rig, runs, arm)
    # Counted without what could not be opened: one entry found, and that is the halt.
    assert [x["found"] for x in _lines(rig, "left_surveyed")] == [1], first
    assert _why(first) == HALT, first
    assert _stops(rig) == [HALT]
    closed.rmdir()
    (root / "left-beneath-a-held-out-root").unlink()
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == HALT, again
    assert len(arm.calls) == 1


def test_a_root_that_cannot_be_opened_where_the_entry_is_settled_is_no_halt_either(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed_clean(rig)
    root = _a_root(rig)
    real = withheld.survey_found

    def survey(roots: Any, *a: Any, **k: Any) -> Any:  # noqa: ANN401
        import sys

        if sys._getframe(2).f_code.co_name != "_left_halted":
            return real(roots, *a, **k)
        # The survey as it reads a root with no permission, taken where the entry is settled.
        with _closed(root):
            return real(roots, *a, **k)

    monkeypatch.setattr(withheld, "survey_found", survey)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == NOT_SURVEYED, f"what could not be opened was read as the halt: {raw!r}"
    assert _stops(rig) == [] and ("killed", None) not in _kinds(rig)
    monkeypatch.undo()
    again = _raw(rig, runs, arm, resume=True)
    assert not isinstance(again, BaselineError) and len(arm.calls) == 2, again


# ------------------------------------------- an error whose session's survey could not be taken


@dataclass
class ErrsWithARootClosed(ErrsAfterItsSession):
    """The arm raises once its session ran, a held-out root without permission at that moment."""

    root: Path | None = None
    mode: int | None = None

    def __call__(self, task: Any, setup: Any, work: Path, **how: Any) -> dict[str, Any]:  # noqa: ANN401
        first = not self.calls
        try:
            return super().__call__(task, setup, work, **how)
        finally:
            if first and self.root is not None:
                self.mode = self.root.stat().st_mode
                self.root.chmod(0)

    def opened(self) -> None:
        if self.root is not None and self.mode is not None:
            self.root.chmod(self.mode)


def _an_error_whose_survey_could_not_be_taken(rig: Rig) -> tuple[Any, ErrsWithARootClosed, Any]:
    runs = _first_place(rig)
    arm = ErrsWithARootClosed(facts=True, root=_a_root(rig))
    try:
        first = _raw(rig, runs, arm)
    finally:
        arm.opened()
    return runs, arm, first


def test_an_error_whose_session_s_survey_could_not_be_taken_says_the_survey_is_owed(
    rig: Rig,
) -> None:
    _runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", f"what could not be opened was read as the halt: {first!r}"
    assert _stops(rig) == ["error"] and len(arm.calls) == 1
    owed = [x.get("survey") for x in _lines(rig, "stopped")]
    assert owed == ["not_taken"], "the error's stop does not say its survey is owed"
    assert first.context.get("survey") == "not_taken", first.context
    words = " ".join(str(first).split())
    assert "this round is resumed first" in words and "nothing is removed" in words, words
    assert str(rig.root) not in words
    assert _lines(rig, "left_surveyed") == []


def test_no_once_more_is_given_until_the_round_s_own_resume_has_taken_the_survey(
    rig: Rig,
) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", first
    # The round is resumed first, nothing removed: its start takes the survey, which is clean.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped" and again.context["because"] == "error", again
    assert [x["found"] for x in _lines(rig, "left_surveyed")] == [0]
    assert _stops(rig) == ["error"] and len(arm.calls) == 1
    # Taken once: a second resume keeps the count it has.
    _raw(rig, runs, arm, resume=True)
    assert [x["found"] for x in _lines(rig, "left_surveyed")] == [0]
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), (
        f"a clean survey did not free the once more: {once!r}"
    )
    assert len(other.calls) == 1


def test_the_once_more_is_refused_while_the_survey_is_still_owed(rig: Rig) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", first
    # A person clears the trial away and asks for the once more, the round never resumed.
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert _why(once) == NOT_SURVEYED, f"a once more was given with no survey ever taken: {once!r}"
    assert other.calls == [] and len(arm.calls) == 1
    words = " ".join(str(once).split())
    assert "The earlier round is resumed first" in words, words
    # With the trial's place gone the survey can no longer be taken over what it was withheld:
    # the resume does not ask again for what no start can give. It refuses the entry as
    # stopped, says that it is so for good, and every later once more is refused.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert "can no longer be" in str(again) and "never run once more" in str(again)
    assert _lines(rig, "left_surveyed") == [] and _stops(rig) == ["error"]
    once, other = _once_more(rig, runs)
    assert _why(once) == NOT_SURVEYED and other.calls == [], once


def test_a_resume_that_still_cannot_take_the_survey_is_refused_and_keeps_nothing(
    rig: Rig,
) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", first
    with _closed(_a_root(rig)):
        again = _resumed(rig, runs, arm)
    assert _why(again) == NOT_SURVEYED, again
    assert _lines(rig, "left_surveyed") == [] and _stops(rig) == ["error"]


def test_what_the_owed_survey_finds_is_the_halt_and_never_run_once_more(rig: Rig) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", first
    planted = _a_root(rig) / "left-beneath-a-held-out-root"
    planted.symlink_to(rig.root)
    again = _resumed(rig, runs, arm)
    planted.unlink()
    assert [x["found"] for x in _lines(rig, "left_surveyed")] == [1], again
    # Whatever is removed since, the count is kept: the entry is the halt at every later start.
    for _ in range(2):
        again = _raw(rig, runs, arm, resume=True)
        assert _why(again) == HALT, again
        assert _stops(rig) == ["error", HALT], "the halt was not named, or named twice"
    assert len(arm.calls) == 1
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert _why(once) == "rerun_refused" and once.context.get("why") == "stop_not_rerun", once
    assert other.calls == []


def test_a_finding_kept_before_the_round_came_to_name_it_still_refuses_the_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", first
    planted = _a_root(rig) / "left-beneath-a-held-out-root"
    planted.symlink_to(rig.root)

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    # The resume takes the survey at its start and is killed before it comes to the entry.
    with monkeypatch.context() as patch:
        patch.setattr(runner, "plan", dies)
        assert _dies(rig, runs, arm, resume=True)
    planted.unlink()
    assert [x["found"] for x in _lines(rig, "left_surveyed")] == [1]
    assert _stops(rig) == ["error"]
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert _why(once) == "rerun_refused" and once.context.get("why") == "stop_not_rerun", once
    assert other.calls == []


def test_a_finding_kept_is_the_halt_where_a_later_start_raises_before_it_comes_to_the_entry(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert _why(first) == "error", first
    planted = _a_root(rig) / "left-beneath-a-held-out-root"
    planted.symlink_to(rig.root)

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(runner, "plan", dies)
        assert _dies(rig, runs, arm, resume=True)
    planted.unlink()
    again = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(again) == HALT, f"a finding the round kept was said as the error: {again!r}"
    assert _stops(rig) == ["error", HALT]


def test_the_error_s_words_ask_for_the_resume_only_while_the_survey_is_still_to_be_taken(
    rig: Rig,
) -> None:
    runs, arm, first = _an_error_whose_survey_could_not_be_taken(rig)
    assert "this round is resumed first" in " ".join(str(first).split()), first
    # Taken at this start, and clean; the setup then raises before the round comes to the entry.
    again = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(again) == "error", again
    assert [x["found"] for x in _lines(rig, "left_surveyed")] == [0]
    assert "resumed first" not in str(again) and "survey" not in again.context, again


def test_an_error_whose_survey_was_taken_and_clean_owes_nothing_as_before(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = ErrsAfterItsSession(facts=True)
    first = _raw(rig, runs, arm)
    assert _why(first) == "error" and "survey" not in first.context, first
    # Taken and clean: the stop says so, which is what its once more is given on.
    assert [x.get("survey") for x in _lines(rig, "stopped")] == ["clean"]
    assert "resumed first" not in str(first)
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert _lines(rig, "left_surveyed") == [], (
        "a survey was taken again for an error that owed none"
    )


# ----------------------------------- a canary's stop is not held up by a survey that fails after


@pytest.mark.parametrize("place", PLACES)
def test_a_survey_that_fails_once_the_canary_s_stop_is_named_does_not_hold_up_its_mark(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    runs, arm = _killed(rig, place)
    real = withheld.survey_found

    def survey(roots: Any, *a: Any, **k: Any) -> Any:  # noqa: ANN401
        import sys

        if sys._getframe(2).f_code.co_name == "_left_halted":
            raise OSError("a root cannot be listed now")
        return real(roots, *a, **k)

    monkeypatch.setattr(withheld, "survey_found", survey)
    raw = _raw(rig, runs, arm, resume=True)
    monkeypatch.undo()
    assert _why(raw) == SEEN, f"the canary's stop was said as the weaker refusal: {raw!r}"
    assert raw.context.get("version_marked") == "true", raw.context
    assert _marks(rig) == [("raw_record", rig.made.version)], "the mark waited for another start"
    assert _kinds(rig) == [("started", None), ("stopped", SEEN), ("killed", None)]
    assert [x["left"].get("survey") for x in _lines(rig, "killed")] == ["not_taken"]
    assert _left(rig) == [] and len(_kept_trials(rig)) == 1


# --------------------------------- a session a stop was named for before it was cleared is cleared


def _planted(rig: Rig) -> dict[str, Path]:
    """What a real session's place holds that the stand-in's does not, put where it would lie."""
    (trial,) = _left(rig)
    sdir = trial / PLACE / "session"
    planted = {
        "key": sdir / "state" / KEY_FILE,
        "login": sdir / "config" / LOGIN_FILE,
        "sentinel": sdir / "state" / "sessions" / "s-1" / "sentinel" / "baseline.json",
    }
    for path in planted.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"held": SECRET}))
    with (sdir / "stdout.jsonl").open("a") as stream:
        stream.write(json.dumps({"type": "user", "message": {"content": f"env {SECRET}"}}) + "\n")
    planted["stdout"] = sdir / "stdout.jsonl"
    return planted


def _cleared(rig: Rig) -> list[tuple[Any, Any]]:
    """Each clearing the ledger names: what came of it, and whether the streams went."""
    return [(x.get("cleared"), x.get("streams_removed")) for x in _lines(rig, "left_cleared")]


def _there(planted: dict[str, Path]) -> list[str]:
    return sorted(name for name, path in planted.items() if os.path.lexists(path))


@pytest.mark.parametrize("place", PLACES)
def test_a_killed_session_that_showed_a_canary_is_cleared_where_an_early_error_names_its_stop(
    rig: Rig, place: str
) -> None:
    runs, arm = _killed(rig, place)
    planted = _planted(rig)
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == SEEN and raw.context.get("version_marked") == "true", raw
    # No credential was in hand (the setup itself raised): its files and the sentinel's record
    # are removed, and the streams it could not be scrubbed from go, their canary marked first.
    assert _there(planted) == [], "the session's credential was left in the place a person keeps"
    sdir = planted["stdout"].parent
    assert read_shown(sdir)[0] is True
    assert _cleared(rig) == [(True, True)]
    assert _stops(rig) == [SEEN]


def test_with_the_credential_in_hand_the_streams_are_scrubbed_and_kept(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed(rig, "visible")
    planted = _planted(rig)

    def errs(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise RuntimeError("the binary could not be measured")

    with monkeypatch.context() as patch:
        patch.setattr(runner, "measure", errs)
        raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == SEEN, raw
    assert _there(planted) == ["stdout"], "the credential's files or the sentinel's record stayed"
    assert SECRET not in planted["stdout"].read_text(), "the credential stayed in the stream"
    assert _cleared(rig) == [(True, False)]


def test_a_clearing_that_fails_does_not_cost_the_stop_and_is_made_at_the_next_start(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed(rig, "visible")
    planted = _planted(rig)

    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise RawArmError("the credential could not be removed")

    with monkeypatch.context() as patch:
        patch.setattr(runner, "clean_left_session", fails)
        raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
        assert _why(raw) == SEEN and raw.context.get("version_marked") == "true", raw
        assert [x["cleared"] for x in _lines(rig, "left_cleared")] == ["RawArmError"]
        # Said once, however often it fails.
        _resumed(rig, runs, arm)
        assert [x["cleared"] for x in _lines(rig, "left_cleared")] == ["RawArmError"]
    assert len(_there(planted)) == 4, "the row's failure removed something"
    # The next start is refused before it comes to the entry (the version reads exposed), and
    # clears the place all the same.
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), again
    assert _there(planted) == [], "a later start left the credential where the session wrote it"
    assert [x["cleared"] for x in _lines(rig, "left_cleared")] == ["RawArmError", True]
    # Done: no later start does it again.
    _raw(rig, runs, arm, resume=True)
    assert len(_lines(rig, "left_cleared")) == 2 and len(arm.calls) == 1


def test_a_session_not_known_to_have_ended_is_not_cleared_until_it_is(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed(rig, "visible")
    planted = _planted(rig)
    with monkeypatch.context() as patch:
        patch.setattr(runner, "living_session", lambda *_a, **_k: "a session that may still run")
        raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == SEEN, raw
    # Its sentinel's record is not taken from under a session whose next hook would remake it.
    assert len(_there(planted)) == 4, "a session not known to have ended was cleared"
    assert [x["cleared"] for x in _lines(rig, "left_cleared")] == ["session_lives"]
    _resumed(rig, runs, arm)
    assert _there(planted) == []


def test_a_killed_session_an_early_error_names_an_error_for_is_cleared_too(rig: Rig) -> None:
    runs = _runs_at(rig, "visible")
    arm = KilledShowing()
    assert _dies(rig, runs, arm)
    planted = _planted(rig)
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(raw) == "error" and _stops(rig) == ["error"], raw
    assert _there(planted) == [], "the session's credential was left under the error's stop"


def test_an_arm_error_after_a_session_that_showed_a_canary_keeps_its_scrubbed_stream(
    rig: Rig,
) -> None:
    runs = _runs_at(rig, "visible")
    raw = _raw(rig, runs, ErrsAfterShowing(canary=_canary(rig)))
    assert _why(raw) == SEEN, raw
    # The credential of this very start was in hand: nothing of the stream is removed.
    assert [(p / PLACE / "session" / "stdout.jsonl").exists() for p in _left(rig)] == [True]
    assert _cleared(rig) == [(True, False)]


def test_a_session_that_ended_and_left_its_record_is_not_cleared_a_second_time(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the move failed in a way of its own")

    monkeypatch.setattr(runner, "_finish", fails)
    runs = _runs_at(rig, "visible")
    arm = Shows(shows={1: _canary(rig)})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == SEEN and _stops(rig) == [SEEN], raw
    monkeypatch.undo()
    (trial,) = _left(rig)
    stream = trial / PLACE / "session" / "stdout.jsonl"
    assert stream.exists()
    # The arm cleared its own session as it ended: neither this start nor a later one, with
    # no credential in hand, takes its streams away.
    _raw(rig, runs, arm, resume=True)
    assert stream.exists(), "a finished session's stream was removed"
    assert _lines(rig, "left_cleared") == []


def test_a_scored_session_whose_record_has_gone_since_is_not_taken_for_one_left_uncleared(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)

    def errs(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise RuntimeError("an error after the score was written")

    arm = StandInArm()
    with monkeypatch.context() as patch:
        patch.setattr(runner, "differences", errs)
        assert _why(_raw(rig, runs, arm)) == "error"
    assert _stops(rig) == ["error_after_score"]
    streams = [p / PLACE / "session" / "stdout.jsonl" for p in _left(rig)]
    assert [p.exists() for p in streams] == [True]
    for trial in _left(rig):
        (trial / "harness" / "raw.json").unlink()
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "trial_not_kept", again
    # The session ended and was cleared by its arm: nothing of it is taken away now or later.
    _raw(rig, runs, arm, resume=True)
    assert [p.exists() for p in streams] == [True], "a finished session's stream was removed"
    assert _lines(rig, "left_cleared") == []


def test_a_clearing_with_no_credential_in_hand_says_why_it_failed_in_words_that_read(
    tmp_path: Path,
) -> None:
    work = tmp_path / "trial" / PLACE
    (work / "session").mkdir(parents=True)
    # A link where the session's state directory would be: its credential cannot be removed.
    (work / "session" / "state").symlink_to(tmp_path)
    with pytest.raises(RawArmError) as refused:
        clean_left_session(work, "", ())
    said = json.loads((work / "cleanup.json").read_text())["error"]
    assert said and "[redacted]" not in said, "no secret was in hand, and the words were cut up"
    assert "[redacted]" not in str(refused.value)


# ------------------------------------------- the words over a mark that failed say one thing


def _scan_fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
    raise OSError("the disk is full")


def _one_thing_said(words: str) -> None:
    assert "nothing can be relied on to mark the version yet" in words, words
    # Nothing is removed before the mark is made: not the record of work either.
    assert "Until the register holds the line, a person removes nothing" in words, words
    assert "then only the trial's record of work is removed" not in words, words
    assert "removed last" not in words, words
    # And once it is made: the record of work alone, the trial kept for the scan it names.
    assert "once the register holds the line, only the trial's record of work is removed" in words
    assert "the trial itself is kept where it lies" in words, words
    assert words.count("record of work is removed") == 1, words


@pytest.mark.parametrize("how", ["finished", "killed"])
def test_the_canary_s_words_over_a_failed_mark_say_one_thing_about_what_is_removed(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    monkeypatch.setattr(exposure, "scan_exposures", _scan_fails)
    if how == "finished":
        raw = _raw(rig, _runs_at(rig, "visible"), Shows(shows={1: _canary(rig)}))
    else:
        runs, arm = _killed(rig, "visible")
        raw = _raw(rig, runs, arm, resume=True)
    monkeypatch.undo()
    assert _why(raw) == SEEN and raw.context.get("version_marked") == "false", raw
    _one_thing_said(" ".join(str(raw).split()))


def test_the_halt_s_words_over_a_failed_mark_say_one_thing_about_what_is_removed(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(exposure, "scan_exposures", _scan_fails)
    raw = _raw(rig, _runs_at(rig, "visible"), HaltedAndShown(says={1: True}))
    monkeypatch.undo()
    assert _why(raw) == HALT and raw.context.get("version_marked") == "false", raw
    words = " ".join(str(raw).split())
    _one_thing_said(words)
    assert "`tiers scan-exposures` is run first" in words, words


def test_the_words_over_a_mark_that_was_made_say_what_is_removed_as_before(rig: Rig) -> None:
    raw = _raw(rig, _runs_at(rig, "visible"), Shows(shows={1: _canary(rig)}))
    assert _why(raw) == SEEN and raw.context.get("version_marked") == "true", raw
    words = " ".join(str(raw).split())
    assert "then only the trial's record of work is removed" in words, words
    assert "removed last, once looked at" in words, words
    assert "Until the register holds the line" not in words, words
