"""The words over a baseline round's record of work lead out of every stop it can stand under.

While a trial of a baseline round and its record of work lie in the store, every other start on
the store is refused in the store's own words. Those words do not know which stop the round stands
under, so they say both ways, and each is true where it is taken:

- the round is resumed first, the cause removed. That settles the trial and removes the record
  where the round was killed, or stopped on a trial's clearing, its move, the check after it or
  an error once the trial was scored;
- a person removes the trial and its record only where that resume refuses the entry (an error
  before any score, a pair that differs whose trial could not be moved), or where it stops on the
  same error again. There the round is resumed once more after the removal, which names the trial
  not kept and frees the pairs the round had not started.

Each row stops a round for real, reads the words another start is given, does what they say and
finds the store free.

And a round that stops on an error after a trial's ``moving`` line says a session had started: the
trial ran and was scored.
"""

from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from round_rig import Rig, StandInArm, make_rig
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    KilledInTheDeepSession,
    _client_tree,
    _first_place,
)
from test_no_raw_trial_is_given_a_second_session_once_its_score_is_written import (
    NOT_KEPT,
    SCORED_ERROR,
    Scorer,
    _erring,
    _kinds,
    _left,
    _recorded_once,
    _records_of_work,
    _run,
    _trial_lines,
    _two_places,
    _why,
)

from physgate.evaluation.baseline import runner, secured
from physgate.evaluation.baseline.runner import BaselineError, RunSet
from physgate.evaluation.per_role.arms import compare

#: The round is resumed first; the record is not what a person starts with.
RESUMED_FIRST = "the cause is removed and the round resumed"
#: Where a person's removal is the way.
BY_HAND = "A person removes the trial and its record"
REFUSED = "only where that resume refuses the entry"
AGAIN = "where it stops on the same error again"
RELEASE = "names the trial not kept and frees the round's later pairs"


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _session(work: Path, _harness: Path) -> None:
    _client_tree(work)


def _other(rig: Rig, runs: RunSet, arm: StandInArm | None = None) -> Any:  # noqa: ANN401
    """Another round started on the store, beside the one that stopped."""
    return _run(rig, runs, arm or StandInArm(), out=rig.root / "other")


def _words(rig: Rig, runs: RunSet) -> str:
    """What another start on the store is told while the stopped round's work lies there."""
    other = _other(rig, runs)
    assert _why(other) == "work_left", getattr(other, "context", other)
    said = str(other)
    # No ban on what is, under some stops, the only way out.
    assert "is not removed by hand" not in said, said
    assert RESUMED_FIRST in said, said
    assert BY_HAND in said and REFUSED in said and AGAIN in said, said
    return said


def _removed_by_hand(rig: Rig) -> None:
    """A person removes the trial left in the work root and its record of work."""
    for left in _left(rig):
        shutil.rmtree(left)
    for record in _records_of_work(rig):
        record.unlink()


def _failing(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
    msg = "the scorer failed"
    raise RuntimeError(msg)


def test_under_an_error_before_any_score_the_resume_refuses_and_the_removal_frees_the_store(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_session)
    assert _why(_run(rig, runs, arm, score=_failing)) == "error"
    assert _kinds(rig) == ["started", "stopped:error"]
    _words(rig, runs)
    # As told: resumed first. The resume refuses the entry and touches nothing.
    again = _run(rig, runs, arm, resume=True)
    assert (_why(again), again.context.get("because")) == ("entry_stopped", "error")
    assert len(_left(rig)) == 1 and len(_records_of_work(rig)) == 1
    # So a person removes the trial and its record, and the store refuses no start for them.
    _removed_by_hand(rig)
    assert _why(_other(rig, runs)) != "work_left"
    assert len(arm.calls) == 1


def test_under_a_pair_that_differs_whose_trial_was_not_moved_the_removal_frees_the_store(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    real = compare.differences

    def differences(*given: Any, **named: Any) -> Any:  # noqa: ANN401
        return [*real(*given, **named), "answered_by: another model"]

    def too_many(_top: int) -> list[Any]:
        raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))

    monkeypatch.setattr(runner, "differences", differences)
    monkeypatch.setattr(secured, "_found", too_many)
    arm = StandInArm(left=_session)
    stopped = _run(rig, runs, arm)
    assert isinstance(stopped, BaselineError), stopped
    # The pair's stop alone: the move that failed after it adds none.
    assert _kinds(rig) == ["started", "stopped:pair"]
    assert len(_left(rig)) == 1 and len(_records_of_work(rig)) == 1
    _words(rig, runs)
    monkeypatch.undo()
    again = _run(rig, runs, arm, resume=True)
    assert (_why(again), again.context.get("because")) == ("entry_stopped", "pair")
    # The move that failed is made again by the start that comes to the entry: the trial lies
    # where the round keeps it, and its record of work is gone with nothing removed by hand.
    assert _left(rig) == [] and _records_of_work(rig) == [], "the resume left the trial unmoved"
    _removed_by_hand(rig)
    assert _why(_other(rig, runs)) != "work_left"
    assert len(arm.calls) == 1


def test_under_an_error_after_the_score_that_comes_again_the_removal_and_one_resume_free_the_pairs(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole, later = _two_places(rig)
    erring = _erring(monkeypatch)
    arm, score = StandInArm(left=_session), Scorer()
    assert _why(_run(rig, whole, arm, score=score)) == "error"
    assert _kinds(rig) == ["started", f"stopped:{SCORED_ERROR}"]
    said = _words(rig, later)
    assert RELEASE in said, said
    # As told: resumed first. The same error again, nothing lost, no second session.
    again = _run(rig, whole, arm, score=score, resume=True)
    assert _why(again) == "error", getattr(again, "context", again)
    assert _kinds(rig) == ["started", f"stopped:{SCORED_ERROR}"]
    assert _why(_other(rig, later)) == "work_left"
    # So a person removes the trial and its record. The round still holds its later pair,
    _removed_by_hand(rig)
    held = _other(rig, later)
    assert _why(held) == "pair_claimed", getattr(held, "context", held)
    # until it is resumed once more, which names the trial not kept, for good;
    last = _run(rig, whole, arm, score=score, resume=True)
    assert _why(last) == NOT_KEPT, getattr(last, "context", last)
    assert _kinds(rig) == ["started", f"stopped:{SCORED_ERROR}", f"stopped:{NOT_KEPT}"]
    assert len(arm.calls) == 1 and score.calls == 1 and _trial_lines(rig) == 0
    # and from then another round takes the later pair (the error was of the first trial's files).
    erring[0] = False
    other_arm = StandInArm(left=_session)
    other = _other(rig, later, other_arm)
    assert not isinstance(other, BaseException), getattr(other, "context", other)
    assert len(other_arm.calls) == 1


def test_under_an_error_after_the_score_whose_cause_is_removed_the_resume_removes_the_record(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    erring = _erring(monkeypatch)
    arm, score = StandInArm(left=_session), Scorer()
    assert _why(_run(rig, runs, arm, score=score)) == "error"
    _words(rig, runs)
    # As told: the cause removed and the round resumed. Nothing is removed by hand.
    erring[0] = False
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert score.calls == 1
    _recorded_once(rig, arm, runs)


def test_after_a_kill_the_resume_settles_the_session_and_removes_the_record(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = KilledInTheDeepSession()
    with pytest.raises(Killed):
        _run(rig, runs, arm)
    # No stop stands: the round was killed while its session ran.
    assert _kinds(rig) == ["started"]
    said = _words(rig, runs)
    assert "where the round was killed or stopped" in said, said
    raw = _run(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _recorded_once(rig, arm, runs, sessions=2)


def test_an_error_after_the_moving_line_says_a_session_had_started(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    real = runner._record_line
    failing = [True]

    def record_line(*given: Any, **named: Any) -> None:  # noqa: ANN401
        if failing[0]:
            msg = "an error after the trial was moved"
            raise RuntimeError(msg)
        real(*given, **named)

    monkeypatch.setattr(runner, "_record_line", record_line)
    arm, score = StandInArm(left=_session), Scorer()
    stopped = _run(rig, runs, arm, score=score)
    assert _why(stopped) == "error", getattr(stopped, "context", stopped)
    # No stop is written past the ``moving`` line: the resume records the trial from its files.
    assert _kinds(rig) == ["started", "moving"]
    assert stopped.context["session_started"] == "true", "a scored trial is said never to have run"
    failing[0] = False
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert score.calls == 1
    _recorded_once(rig, arm, runs)
