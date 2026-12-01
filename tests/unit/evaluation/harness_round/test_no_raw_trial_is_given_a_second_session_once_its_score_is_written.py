"""No raw trial is given a second session once its score is written.

A raw trial is one draw. Once its score is written, a second session of it would be a second
draw after a score exists, so every stop that can come after the score is settled by the round's
own resume from the trial's files, once a person has removed the cause, and never by running the
trial once more:

- a move that failed (its place beneath the round taken, a copy across filesystems cut short or
  whole with its source not removed) joins the stops of the check around the move;
- an error that came once the score file was written where the session ran. Which error that
  is rests on the file, read as the round reads it, not on when the error came; one before any
  score is still a stop a trial is run once more for.

A session that was no trial (the usage limit ended it) and whose move failed is settled the same
way and then stands as its own line says: it was never scored, and the session that follows in
its own round is the entry's first.

A settle is never said, and nothing is recorded, over a store that does not read clean or a
trial that is gone: the check is made whether or not the trial's record of work is still there,
and a trial that does not lie where the round keeps it stops the entry for good. A round that
stands under such stops alone keeps the pairs it has not started. And a stop on what may be an
exposure keeps a trial from the raw arm also where its harness trial was run once more.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from round_rig import PRICES, SCORED, Rig, StandInArm, make_rig, setup_for, steps
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _baseline,
    _client_tree,
    _first_place,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    _unsure,
)
from test_the_two_arms_wait_for_the_usage_limit_alike_and_count_a_pair_once import _installed

from physgate.evaluation.baseline import record as records
from physgate.evaluation.baseline import runner, secured
from physgate.evaluation.baseline.audit import audit_raw
from physgate.evaluation.baseline.cli import replaced_run
from physgate.evaluation.baseline.pairs import standing_in
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits, RunSet, run_baseline
from physgate.evaluation.harness_round import HARNESS_ROUNDS, ROUND_RECORD, run_round
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms import compare
from physgate.evaluation.tiers.store import PLACE, WORKING, role_root, withheld_root, work_root
from physgate.orchestrator import session_files

UNSURE = "withheld_file_unsure"
NOT_CLEARED = "place_not_cleared"
MOVE = "move"
SCORED_ERROR = "error_after_score"
NOT_KEPT = "trial_not_kept"
OUTSIDE = "name_outside_the_place"
#: After the stand-in usage limit's reset.
RESET = 1794572400
LATER = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


class Scorer:
    """The stand-in scorer, counting its calls: a trial is scored once."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, _task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
        self.calls += 1
        return dict(SCORED)


def _run(
    rig: Rig,
    runs: RunSet,
    arm: Any,  # noqa: ANN401
    *,
    out: Path | None = None,
    score: Any = None,  # noqa: ANN401
    **how: Any,  # noqa: ANN401
) -> Any:  # noqa: ANN401
    """The raw round, or what refused or stopped it."""
    try:
        return run_baseline(
            store=rig.made.store,
            role="control",
            version=rig.made.version,
            runs=runs,
            out=out or rig.root / "raw",
            setup_for=setup_for,
            score=score or Scorer(),
            prices=load_price_sheet(PRICES),
            arm=arm,
            sleep=lambda _s: None,
            **how,
        )
    except (BaselineError, RoundWaits) as exc:
        return exc


def _why(outcome: Any) -> Any:  # noqa: ANN401
    return outcome.context.get("refused_because") if isinstance(outcome, BaselineError) else None


def _visible(rig: Rig) -> RunSet:
    """A harness round of one visible place, and its one-entry set."""
    status, summary = run_round(
        rig.inputs(tiers=("visible",), trials=1, tasks=1, seed_base=1, order_seed=1124),
        driver=rig.driver(),
        scorer=lambda _t, _a: dict(SCORED),
        sleep=lambda _: None,
    )
    assert status == "done", summary
    runs = RunSet.model_validate_json(next((rig.root / "out").glob("**/*runs.json")).read_bytes())
    for entry in runs.trials:
        _installed(Path(entry.run_dir))
    return runs


def _lines(out: Path) -> list[dict[str, Any]]:
    return steps(json.loads(line) for line in (out / "ledger.jsonl").read_text().splitlines())


def _kinds(rig: Rig, out: Path | None = None) -> list[str]:
    """The first entry's ledger lines by kind, a stop with its name."""
    lines = [x for x in _lines(out or rig.root / "raw") if x.get("index") == 0]
    return [f"stopped:{x['because']}" if x["kind"] == "stopped" else x["kind"] for x in lines]


def _trial_lines(rig: Rig) -> int:
    """How many trial lines the round's records hold, protected and visible together."""
    files = [*_baseline(rig).glob("*/trials.jsonl"), *(rig.root / "raw").glob("trials.jsonl")]
    return sum(len(f.read_text().splitlines()) for f in files)


def _left(rig: Rig) -> list[Path]:
    """The trials still in the store's work root."""
    return sorted(p.parent for p in work_root(rig.made.store, "control").glob(f"*/{PLACE}"))


def _records_of_work(rig: Rig) -> list[Path]:
    root = role_root(rig.made.store, "control")
    return sorted(p for p in root.iterdir() if p.name.endswith(WORKING))


def _planted(rig: Rig) -> Path:
    return withheld_root(rig.made.store, "control") / "planted"


def _plants(rig: Rig) -> Any:  # noqa: ANN401 - what a session leaves
    """A link beside the trial beneath the withheld root, where no clearing of it reaches."""

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        _planted(rig).mkdir()
        (_planted(rig) / "x").symlink_to(work)

    return leave


def _recorded_once(rig: Rig, arm: StandInArm, runs: RunSet, *, sessions: int = 1) -> None:
    """The round ended with the entry recorded once, nothing left, and its records derive again."""
    assert len(arm.calls) == sessions, "the trial was given to the raw arm again"
    kinds = _kinds(rig)
    assert kinds.count("recorded") == 1 and kinds[-1] == "recorded", kinds
    assert _trial_lines(rig) == 1
    assert _left(rig) == [] and _records_of_work(rig) == []
    assert _unsure(rig) == []
    found = audit_raw(
        store=rig.made.store,
        role="control",
        version=rig.made.version,
        runs=runs,
        out=rig.root / "raw",
        prices=load_price_sheet(PRICES),
        score=lambda _t, _a: dict(SCORED),
    )
    assert found == [], found


def _once_more(rig: Rig, runs: RunSet) -> Any:  # noqa: ANN401
    """The entry asked for once more, as a new round of its one entry."""
    return _run(rig, runs, StandInArm(), out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")


def _never_once_more(rig: Rig, runs: RunSet) -> None:
    once = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a scored trial was given to the raw arm once more"
    assert once.context.get("why") == "stop_not_rerun", once.context


# -- a settle is never said over an unclean store or a trial that is gone -------------------------


def test_a_resume_makes_the_check_though_the_record_of_work_was_removed_by_hand(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig))
    assert _why(_run(rig, runs, arm)) == UNSURE
    # A person removes the trial's record of work, and not the cause.
    for record in _records_of_work(rig):
        record.unlink()
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == UNSURE, "the trial was recorded over a store that halts every session"
    assert _kinds(rig) == ["started", "moving", f"stopped:{UNSURE}"]
    assert _trial_lines(rig) == 0 and _unsure(rig) != []
    # The cause removed: the same resume records the trial, from where the round kept it.
    shutil.rmtree(_planted(rig))
    raw = _run(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert _kinds(rig)[2:] == [f"stopped:{UNSURE}", "stop_cleared", "recorded"]
    _recorded_once(rig, arm, runs)


def _not_cleared(rig: Rig, runs: RunSet, arm: StandInArm, monkeypatch: pytest.MonkeyPatch) -> None:
    """The round stopped where the trial ran, its directory not cleared; the cause then gone."""
    walked = secured._found

    def too_many(_top: int) -> list[Any]:
        raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))

    monkeypatch.setattr(secured, "_found", too_many)
    assert _why(_run(rig, runs, arm)) == NOT_CLEARED
    monkeypatch.setattr(secured, "_found", walked)


@pytest.mark.parametrize("gone", ["where it ran", "moved", "the moved trial's record"])
def test_a_trial_deleted_by_hand_under_a_stop_is_never_said_settled(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    runs = _first_place(rig)
    arm = StandInArm()
    if gone != "where it ran":
        arm.left = _plants(rig)
        assert _why(_run(rig, runs, arm)) == UNSURE
        shutil.rmtree(_planted(rig))
        (kept,) = (p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}"))
        if gone == "moved":
            shutil.rmtree(kept)
        else:
            (kept / "harness" / "raw.json").unlink()
        stop = UNSURE
    else:
        _not_cleared(rig, runs, arm, monkeypatch)
        (left,) = _left(rig)
        shutil.rmtree(left)
        stop = NOT_CLEARED
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == NOT_KEPT, getattr(again, "context", again)
    # Nothing says the stop was settled, and the record of work is where it was.
    assert _kinds(rig) == ["started", "moving", f"stopped:{stop}", f"stopped:{NOT_KEPT}"]
    assert len(_records_of_work(rig)) == 1 and _trial_lines(rig) == 0
    # For good: not in its round, and not once more.
    last = _run(rig, runs, arm, resume=True)
    assert (_why(last), last.context.get("because")) == ("entry_stopped", NOT_KEPT)
    for record in _records_of_work(rig):
        record.unlink()
    _never_once_more(rig, runs)
    assert len(arm.calls) == 1


def _two_places(rig: Rig) -> tuple[RunSet, RunSet]:
    """A harness round of two visible places: its whole set and the second place's own."""
    status, summary = run_round(
        rig.inputs(), driver=rig.driver(), scorer=lambda _t, _a: dict(SCORED), sleep=lambda _: None
    )
    assert status == "done", summary
    sets = []
    for path in (rig.root / "out" / "visible.runs.json", rig.root / "out/trials/0001.runs.json"):
        runs = RunSet.model_validate_json(path.read_bytes())
        for entry in runs.trials:
            _installed(Path(entry.run_dir))
        sets.append(runs)
    assert len(sets[0].trials) == 2
    return sets[0], sets[1]


def test_a_round_under_a_stop_of_its_move_keeps_its_later_pair_with_the_record_of_work_gone(
    rig: Rig,
) -> None:
    whole, later = _two_places(rig)
    arm = StandInArm(left=_plants(rig))
    assert _why(_run(rig, whole, arm)) == UNSURE
    # While the record of work is there every other start is refused, in words that ask for
    # the cause to be removed and the round resumed, not for the record to be removed.
    other = _run(rig, later, StandInArm(), out=rig.root / "other")
    assert _why(other) == "work_left", getattr(other, "context", other)
    assert "the cause is removed and the round resumed" in str(other), str(other)
    # The record removed by hand all the same, the cause too: the stop still stands, and the
    # pair the round has not started is still its own.
    shutil.rmtree(_planted(rig))
    for record in _records_of_work(rig):
        record.unlink()
    other_arm = StandInArm()
    other = _run(rig, later, other_arm, out=rig.root / "other")
    assert _why(other) == "pair_claimed", "another round took a pair the stopped round still holds"
    assert other_arm.calls == []
    arm.left = None
    raw = _run(rig, whole, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert len(arm.calls) == 2


def _line(kind: str, index: int, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"kind": kind, "index": index, **more}


ROUND = {"kind": "round", "round": "r"}


@pytest.mark.parametrize(
    ("because", "later"),
    [
        (MOVE, "claimed"),
        (SCORED_ERROR, "claimed"),
        (UNSURE, "claimed"),
        # Stops no resume settles: the round never reaches its later entries.
        ("error", "free"),
        ("pair", "free"),
        (NOT_KEPT, "free"),
        (OUTSIDE, "free"),
        ("held_out_seen", "free"),
    ],
)
def test_a_round_gives_up_its_later_pairs_only_under_a_stop_no_resume_settles(
    because: str, later: str
) -> None:
    lines = [ROUND, _line("started", 0), _line("stopped", 0, because=because)]
    assert standing_in(lines, 0) == "stopped"
    assert standing_in(lines, 1) == later
    # One stop no resume settles beside one it does: given up.
    both = [*lines, _line("stopped", 0, because=NOT_KEPT)]
    assert standing_in(both, 1) == "free"


# -- a failed move is settled, never run once more ------------------------------------------------


def _round_of(work: Path) -> str:
    """The round's id, from the name of a trial's directory in the work root."""
    return work.parent.name.split("-")[-3]


def test_a_scored_protected_trial_whose_move_failed_is_moved_and_recorded_on_resume(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    taken: list[Path] = []

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        taken.append(_baseline(rig) / _round_of(work) / "0000-1")
        taken[0].mkdir(parents=True)

    arm, score = StandInArm(left=leave), Scorer()
    raw = _run(rig, runs, arm, score=score)
    assert isinstance(raw, BaselineError), "the move was not refused"
    assert _kinds(rig) == ["started", "moving", f"stopped:{MOVE}"]
    # The cause still there: the same stop again, nothing lost, nothing run.
    again = _run(rig, runs, arm, score=score, resume=True)
    assert _why(again) == MOVE, getattr(again, "context", again)
    assert _kinds(rig) == ["started", "moving", f"stopped:{MOVE}"]
    assert len(_left(rig)) == 1 and len(_records_of_work(rig)) == 1 and _trial_lines(rig) == 0
    # A person removes what took the trial's place: the resume moves and records it.
    taken[0].rmdir()
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert _kinds(rig) == ["started", "moving", f"stopped:{MOVE}", "stop_cleared", "recorded"]
    assert score.calls == 1, "the trial was scored again"
    _recorded_once(rig, arm, runs)


def test_a_scored_trial_whose_move_failed_is_never_run_once_more_as_a_new_round(rig: Rig) -> None:
    runs = _first_place(rig)
    taken: list[Path] = []

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        taken.append(_baseline(rig) / _round_of(work) / "0000-1")
        taken[0].mkdir(parents=True)

    arm = StandInArm(left=leave)
    assert isinstance(_run(rig, runs, arm), BaselineError)
    assert _kinds(rig)[-1] == f"stopped:{MOVE}"
    # The trial and its record of work taken away by hand, so nothing but the stop refuses.
    kept_aside = rig.root / "aside"
    shutil.move(str(_left(rig)[0]), str(kept_aside))
    for record in _records_of_work(rig):
        record.unlink()
    taken[0].rmdir()
    _never_once_more(rig, runs)


def _cross_filesystem(monkeypatch: pytest.MonkeyPatch, rig: Rig) -> None:
    """Every rename of a trial's directory out of the work root fails as across filesystems."""
    real = os.rename
    root = os.path.realpath(work_root(rig.made.store, "control"))

    def rename(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        if os.path.realpath(os.path.dirname(os.fspath(src))) == root:
            raise OSError(errno.EXDEV, os.strerror(errno.EXDEV))
        real(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "rename", rename)


def _kept_visible(rig: Rig) -> Path:
    return rig.root / "raw" / "work" / "0000-1"


def _leaves_notes(work: Path, _harness: Path) -> None:
    _client_tree(work)
    (work / "worktree" / "notes.txt").write_text("the session's own")


def _whole(trial: Path) -> None:
    """Everything the trial is recorded from, and what its session left, is there."""
    assert (trial / "harness" / "raw.json").is_file(), "the trial's record is gone"
    assert (trial / "harness" / "score.json").is_file(), "the trial's score is gone"
    assert (trial / PLACE / "worktree" / "notes.txt").read_text() == "the session's own"
    assert (trial / PLACE / "session" / "stdout.jsonl").is_file(), "the session's stream is gone"


def _source_removal_cut_short(
    monkeypatch: pytest.MonkeyPatch, rig: Rig, failure: BaseException
) -> Any:  # noqa: ANN401
    """Removing a copied trial from the work root removes its harness's files, then fails."""
    real = shutil.rmtree
    root = os.path.realpath(work_root(rig.made.store, "control"))

    def rmtree(path: Any, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        if os.path.realpath(os.path.dirname(os.fspath(path))) == root:
            real(os.path.join(os.fspath(path), "harness"))
            raise failure
        real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    return real


@pytest.mark.parametrize("killed", [False, True], ids=["the removal failed", "killed in it"])
def test_a_visible_trial_copied_whole_is_never_made_again_from_what_its_removal_left(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, killed: bool
) -> None:
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    failure = Killed() if killed else OSError(errno.EACCES, os.strerror(errno.EACCES))
    real = _source_removal_cut_short(monkeypatch, rig, failure)
    arm, score = StandInArm(left=_leaves_notes), Scorer()
    if killed:
        with pytest.raises(Killed):
            _run(rig, runs, arm, score=score)
        assert _kinds(rig) == ["started", "moving", "copying", "copied"]
    else:
        assert _why(_run(rig, runs, arm, score=score)) == MOVE
        assert _kinds(rig) == ["started", "moving", "copying", "copied", f"stopped:{MOVE}"]
    # The copy beneath the round is whole; what is left in the work root is not.
    _whole(_kept_visible(rig))
    (left,) = _left(rig)
    assert not (left / "harness").exists()
    monkeypatch.setattr(shutil, "rmtree", real)
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _whole(_kept_visible(rig))
    assert score.calls == 1, "the trial was scored again"
    assert ("stop_cleared" in _kinds(rig)) is (not killed)
    _recorded_once(rig, arm, runs)


def test_a_visible_trial_whose_copy_was_cut_short_is_copied_again_and_recorded_on_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    real = session_files.open_beneath
    failing = [True]

    def open_beneath(anchor: Path, names: Any, **kwargs: Any) -> int:  # noqa: ANN401
        if failing[0] and names[-1] == "notes.txt":
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        return real(anchor, names, **kwargs)

    monkeypatch.setattr(runner, "open_beneath", open_beneath)
    arm, score = StandInArm(left=_leaves_notes), Scorer()
    assert _why(_run(rig, runs, arm, score=score)) == MOVE
    # Each copy says what the trial is before it begins; the one that failed left nothing.
    assert _kinds(rig) == ["started", "moving", "copying", f"stopped:{MOVE}"]
    assert not os.path.lexists(_kept_visible(rig)) and len(_left(rig)) == 1
    again = _run(rig, runs, arm, score=score, resume=True)
    assert _why(again) == MOVE, getattr(again, "context", again)
    assert _kinds(rig)[2:] == ["copying", f"stopped:{MOVE}", "copying"] and len(_left(rig)) == 1
    failing[0] = False
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _whole(_kept_visible(rig))
    assert _kinds(rig)[5:] == ["copying", "copied", "stop_cleared", "recorded"]
    assert score.calls == 1
    _recorded_once(rig, arm, runs)


def _files(root: Path) -> dict[str, bytes]:
    return {
        str(x.relative_to(root)): x.read_bytes() for x in sorted(root.rglob("*")) if x.is_file()
    }


def _killed_at_the_line(monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    """The round's process is killed as it comes to write its first ledger line of ``kind``."""
    real = runner.Ledger.write

    def write(ledger: Any, line: Any) -> None:  # noqa: ANN401
        if line.get("kind") == kind:
            raise Killed
        real(ledger, line)

    monkeypatch.setattr(runner.Ledger, "write", write)


def test_a_copy_a_kill_cut_short_is_never_removed_on_resume_and_is_refused_by_what_was_found(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    real_copy, real_rmtree = runner._copy_entry, shutil.rmtree

    def copy_entry(anchor: Path, names: Any, *args: Any) -> None:  # noqa: ANN401
        # Killed outright in the copy: nothing of the round runs after it, its cleanup neither.
        if names[-1] == "notes.txt":
            monkeypatch.setattr(shutil, "rmtree", lambda *_a, **_k: None)
            raise Killed
        real_copy(anchor, names, *args)

    monkeypatch.setattr(runner, "_copy_entry", copy_entry)
    arm, score = StandInArm(left=_leaves_notes), Scorer()
    with pytest.raises(Killed):
        _run(rig, runs, arm, score=score)
    monkeypatch.setattr(shutil, "rmtree", real_rmtree)
    monkeypatch.setattr(runner, "_copy_entry", real_copy)
    assert _kinds(rig) == ["started", "moving", "copying"]
    (left,) = _left(rig)
    part, whole = _files(_kept_visible(rig)), _files(left)
    # Less than the trial lies beneath the round, its record among it: by names it could
    # be taken for the trial, or for something to clear away. It is neither.
    assert "harness/raw.json" in part and len(part) < len(whole)
    for _ in range(2):
        again = _run(rig, runs, arm, score=score, resume=True)
        assert _why(again) == "stray_place", getattr(again, "context", again)
        assert "not a whole copy" in str(again) and "harness/raw.json" in str(again)
        assert _files(_kept_visible(rig)) == part and _files(left) == whole
        assert _kinds(rig) == ["started", "moving", "copying"]
    # A person removes what the copy made; the move is made again, and the trial recorded.
    shutil.rmtree(_kept_visible(rig))
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _whole(_kept_visible(rig))
    assert score.calls == 1
    _recorded_once(rig, arm, runs)


@pytest.mark.parametrize("differs", [None, "kept", "source", "added", "no_manifest"])
def test_two_copies_a_kill_left_are_one_trial_only_where_both_are_what_the_manifest_says(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, differs: str | None
) -> None:
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    # The copy ended, and the kill came before the line that says it is whole.
    _killed_at_the_line(monkeypatch, "copied")
    arm, score = StandInArm(left=_leaves_notes), Scorer()
    with pytest.raises(Killed):
        _run(rig, runs, arm, score=score)
    monkeypatch.undo()
    assert _kinds(rig) == ["started", "moving", "copying"]
    (left,) = _left(rig)
    assert _files(_kept_visible(rig)) == _files(left)
    if differs == "kept":
        (_kept_visible(rig) / PLACE / "worktree" / "notes.txt").write_text("the session's 0wn")
    elif differs == "source":
        (left / PLACE / "worktree" / "notes.txt").write_text("the session's 0wn")
    elif differs == "added":
        (left / PLACE / "worktree" / "made-since.txt").write_text("x")
    elif differs == "no_manifest":
        # As a writer that kept no manifest before the copy would have left the ledger.
        ledger = rig.root / "raw" / "ledger.jsonl"
        kept_lines = [x for x in ledger.read_text().splitlines() if '"kind":"copying"' not in x]
        ledger.write_text("\n".join(kept_lines) + "\n")
    kept, source = _files(_kept_visible(rig)), _files(left)
    again = _run(rig, runs, arm, score=score, resume=True)
    if differs is None:
        # Each is the trial, file for file: the copy is said whole now, and is the trial.
        assert not isinstance(again, BaseException), getattr(again, "context", again)
        assert _kinds(rig)[2:] == ["copying", "copied", "recorded"]
        assert _files(_kept_visible(rig)) == kept and not _left(rig)
        assert score.calls == 1
        _recorded_once(rig, arm, runs)
        return
    assert _why(again) == "stray_place", getattr(again, "context", again)
    if differs == "no_manifest":
        assert "kept no manifest" in str(again)
    assert _files(_kept_visible(rig)) == kept and _files(left) == source
    copying = [] if differs == "no_manifest" else ["copying"]
    assert _kinds(rig) == ["started", "moving", *copying]
    assert score.calls == 1 and len(arm.calls) == 1


def test_a_copy_s_manifest_line_that_cannot_be_written_refuses_by_name_and_stops_nothing(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The ledger's line that keeps the manifest before a copy begins cannot be written: the
    # start goes no further, by that refusal's own name, not as a move that failed, and the
    # trial stays where it ran.
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    real = runner.Ledger.write

    def write(ledger: Any, line: Any) -> None:  # noqa: ANN401
        if line.get("kind") == "copying":
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real(ledger, line)

    monkeypatch.setattr(runner.Ledger, "write", write)
    arm, score = StandInArm(left=_leaves_notes), Scorer()
    refused = _run(rig, runs, arm, score=score)
    assert _why(refused) == "ledger_not_written", getattr(refused, "context", refused)
    assert refused.context.get("line") == "copying"
    assert len(_left(rig)) == 1


def test_what_a_removal_left_of_a_whole_copy_is_removed_only_where_it_is_part_of_that_trial(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    real = _source_removal_cut_short(monkeypatch, rig, Killed())
    arm, score = StandInArm(left=_leaves_notes), Scorer()
    with pytest.raises(Killed):
        _run(rig, runs, arm, score=score)
    monkeypatch.setattr(shutil, "rmtree", real)
    (left,) = _left(rig)
    # Something made in the work root's place since the copy was whole.
    (left / PLACE / "worktree" / "made-since.txt").write_text("x")
    kept = _files(_kept_visible(rig))
    again = _run(rig, runs, arm, score=score, resume=True)
    assert _why(again) == "stray_place", getattr(again, "context", again)
    assert "made-since.txt" in str(again)
    assert (
        _files(_kept_visible(rig)) == kept
        and (left / PLACE / "worktree" / "made-since.txt").exists()
    )
    (left / PLACE / "worktree" / "made-since.txt").unlink()
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _recorded_once(rig, arm, runs)


def test_what_took_a_visible_trial_s_place_is_left_as_it_is_until_a_person_removes_it(
    rig: Rig,
) -> None:
    runs = _visible(rig)

    def leave(work: Path, _harness: Path) -> None:
        _leaves_notes(work, _harness)
        _kept_visible(rig).mkdir(parents=True)
        (_kept_visible(rig) / "someone-s.txt").write_text("not the round's")

    arm = StandInArm(left=leave)
    assert _why(_run(rig, runs, arm)) == MOVE
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == MOVE, getattr(again, "context", again)
    assert (_kept_visible(rig) / "someone-s.txt").read_text() == "not the round's"
    assert _kinds(rig) == ["started", "moving", f"stopped:{MOVE}"] and len(_left(rig)) == 1
    shutil.rmtree(_kept_visible(rig))
    raw = _run(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _whole(_kept_visible(rig))
    _recorded_once(rig, arm, runs)


def test_an_empty_directory_in_a_visible_trial_s_place_is_no_cause_a_person_must_remove(
    rig: Rig,
) -> None:
    runs = _visible(rig)

    def leave(work: Path, _harness: Path) -> None:
        _leaves_notes(work, _harness)
        _kept_visible(rig).mkdir(parents=True)

    arm = StandInArm(left=leave)
    assert _why(_run(rig, runs, arm)) == MOVE
    assert _kinds(rig) == ["started", "moving", f"stopped:{MOVE}"]
    # It holds nothing: the resume takes it away and moves the trial there.
    raw = _run(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    _whole(_kept_visible(rig))
    _recorded_once(rig, arm, runs)


def test_a_whole_copy_deleted_by_hand_is_never_made_again_from_what_its_removal_left(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _visible(rig)
    _cross_filesystem(monkeypatch, rig)
    real = _source_removal_cut_short(monkeypatch, rig, Killed())
    arm = StandInArm(left=_leaves_notes)
    with pytest.raises(Killed):
        _run(rig, runs, arm)
    monkeypatch.setattr(shutil, "rmtree", real)
    shutil.rmtree(_kept_visible(rig))
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == NOT_KEPT, getattr(again, "context", again)
    # The entry's one stop: no other stood before it.
    assert _kinds(rig) == ["started", "moving", "copying", "copied", f"stopped:{NOT_KEPT}"]
    # What the removal left is not moved in the trial's place.
    assert not os.path.lexists(_kept_visible(rig)) and len(_left(rig)) == 1
    assert _trial_lines(rig) == 0 and len(arm.calls) == 1
    # And with what is left taken away by hand, the trial is still not run once more.
    shutil.move(str(_left(rig)[0]), str(rig.root / "aside"))
    for record in _records_of_work(rig):
        record.unlink()
    _never_once_more(rig, runs)


def test_a_session_the_limit_ended_whose_move_failed_runs_in_its_own_round_as_it_would_have(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    taken: list[Path] = []

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        taken.append(_baseline(rig) / _round_of(work) / "0000-1")
        taken[0].mkdir(parents=True)

    arm = StandInArm(left=leave, limited={1: RESET})
    raw = _run(rig, runs, arm, now=lambda: LATER)
    assert isinstance(raw, BaselineError)
    assert _kinds(rig) == ["started", "limit", f"stopped:{MOVE}"]
    taken[0].rmdir()
    arm.left = None
    raw = _run(rig, runs, arm, resume=True, now=lambda: LATER)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    # The limited session was no trial and was never scored: the entry's own session follows.
    assert _kinds(rig)[2:] == [f"stopped:{MOVE}", "stop_cleared", "started", "moving", "recorded"]
    _recorded_once(rig, arm, runs, sessions=2)


# -- an error once the score is written is settled, never run once more ---------------------------


def _erring(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """The pair's comparison, which follows the score, raises while the flag is set."""
    real = compare.differences
    erring = [True]

    def differences(*given: Any, **named: Any) -> Any:  # noqa: ANN401
        if erring[0]:
            msg = "an error after the score was written"
            raise RuntimeError(msg)
        return real(*given, **named)

    monkeypatch.setattr(runner, "differences", differences)
    return erring


def test_a_trial_stopped_on_an_error_after_its_score_is_finished_from_its_files_on_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    erring = _erring(monkeypatch)
    arm, score = StandInArm(left=lambda work, _h: _client_tree(work)), Scorer()
    raw = _run(rig, runs, arm, score=score)
    assert _why(raw) == "error" and raw.context["session_started"] == "true"
    assert _kinds(rig) == ["started", f"stopped:{SCORED_ERROR}"]
    (left,) = _left(rig)
    assert (left / "harness" / "score.json").is_file()
    # It fails again: the stop stands under the same name, nothing lost, no second session.
    again = _run(rig, runs, arm, score=score, resume=True)
    assert _why(again) == "error", getattr(again, "context", again)
    assert again.context["session_started"] == "true"
    assert _kinds(rig) == ["started", f"stopped:{SCORED_ERROR}"]
    assert len(arm.calls) == 1 and len(_left(rig)) == 1 and _trial_lines(rig) == 0
    # The cause removed: the resume finishes the trial from the files it was scored from.
    erring[0] = False
    raw = _run(rig, runs, arm, score=score, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert _kinds(rig) == [
        "started",
        f"stopped:{SCORED_ERROR}",
        "stop_cleared",
        "moving",
        "recorded",
    ]
    assert score.calls == 1, "the trial was scored again"
    _recorded_once(rig, arm, runs)


def test_a_trial_stopped_on_an_error_after_its_score_is_never_run_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    _erring(monkeypatch)
    arm = StandInArm(left=lambda work, _h: _client_tree(work))
    assert _why(_run(rig, runs, arm)) == "error"
    # The trial and its record of work taken away by hand, so nothing but the stop refuses.
    shutil.move(str(_left(rig)[0]), str(rig.root / "aside"))
    for record in _records_of_work(rig):
        record.unlink()
    _never_once_more(rig, runs)


@pytest.mark.parametrize("gone", ["the trial", "its record", "its score"])
def test_a_scored_trial_whose_files_are_gone_is_never_taken_for_a_killed_session_and_run_again(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    runs = _first_place(rig)
    erring = _erring(monkeypatch)
    arm = StandInArm(left=lambda work, _h: _client_tree(work))
    assert _why(_run(rig, runs, arm)) == "error"
    (left,) = _left(rig)
    if gone == "the trial":
        shutil.rmtree(left)
    else:
        (left / "harness" / ("raw.json" if gone == "its record" else "score.json")).unlink()
    erring[0] = False
    again = _run(rig, runs, arm, resume=True)
    assert len(arm.calls) == 1, "a scored trial was given a second session"
    assert _why(again) == NOT_KEPT, getattr(again, "context", again)
    assert _kinds(rig) == ["started", f"stopped:{SCORED_ERROR}", f"stopped:{NOT_KEPT}"]
    assert _trial_lines(rig) == 0


def test_an_error_before_any_score_is_still_a_stop_a_trial_is_run_once_more_for(rig: Rig) -> None:
    runs = _first_place(rig)

    def failing(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
        msg = "the scorer failed"
        raise RuntimeError(msg)

    arm = StandInArm(left=lambda work, _h: _client_tree(work))
    assert _why(_run(rig, runs, arm, score=failing)) == "error"
    assert _kinds(rig) == ["started", "stopped:error"]
    # In its own round it stays stopped; as a new round of its one entry it runs once more.
    again = _run(rig, runs, arm, resume=True)
    assert (_why(again), again.context.get("because")) == ("entry_stopped", "error")
    shutil.move(str(_left(rig)[0]), str(rig.root / "aside"))
    for record in _records_of_work(rig):
        record.unlink()
    once = _once_more(rig, runs)
    assert not isinstance(once, BaseException), getattr(once, "context", once)
    assert once.rerun_of is not None and once.rerun_of["because"] == "stopped:error"


def test_a_score_file_a_failed_write_cut_short_is_no_score(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    real = records.write_new

    def cut(path: Path, payload: bytes) -> None:
        if path.name != "score.json":
            real(path, payload)
            return
        path.write_bytes(payload[: len(payload) // 2])
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(runner, "write_new", cut)
    arm = StandInArm(left=lambda work, _h: _client_tree(work))
    assert _why(_run(rig, runs, arm)) == "error"
    (left,) = _left(rig)
    assert (left / "harness" / "score.json").is_file()
    assert _kinds(rig) == ["started", "stopped:error"]


def test_a_resume_past_the_error_that_then_finds_the_pair_differs_leaves_the_pair_s_stop_alone(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    real = compare.differences
    erring = [True]

    def differences(*given: Any, **named: Any) -> Any:  # noqa: ANN401
        if erring[0]:
            msg = "an error after the score was written"
            raise RuntimeError(msg)
        return [*real(*given, **named), "answered_by: another model"]

    monkeypatch.setattr(runner, "differences", differences)
    arm = StandInArm(left=lambda work, _h: _client_tree(work))
    assert _why(_run(rig, runs, arm)) == "error"
    erring[0] = False
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == "pair_differs", getattr(again, "context", again)
    # And the check after the pair's move, kept clean: what its once more is given on.
    assert _kinds(rig) == [
        "started",
        f"stopped:{SCORED_ERROR}",
        "stop_cleared",
        "stopped:pair",
        "left_surveyed",
    ]
    assert len(arm.calls) == 1
    # The entry stands as a pair that differs does: stopped in its round, once more as a new one.
    monkeypatch.setattr(runner, "differences", real)
    once = _once_more(rig, runs)
    assert not isinstance(once, BaseException), getattr(once, "context", once)
    assert once.rerun_of is not None and once.rerun_of["because"] == "stopped:pair"


# -- the ledger names what a resume met -----------------------------------------------------------


def test_a_resume_that_fails_for_another_cause_names_it_and_both_are_settled_together(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig))
    _not_cleared(rig, runs, arm, monkeypatch)
    # The clearing passes now; the check after the move finds what the session planted.
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == UNSURE, getattr(again, "context", again)
    assert _kinds(rig) == ["started", "moving", f"stopped:{NOT_CLEARED}", f"stopped:{UNSURE}"]
    # The same cause again writes no third line.
    assert _why(_run(rig, runs, arm, resume=True)) == UNSURE
    assert _kinds(rig) == ["started", "moving", f"stopped:{NOT_CLEARED}", f"stopped:{UNSURE}"]
    shutil.rmtree(_planted(rig))
    raw = _run(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    (settled,) = [x for x in _lines(rig.root / "raw") if x["kind"] == "stop_cleared"]
    assert settled["stops"] == [NOT_CLEARED, UNSURE]
    _recorded_once(rig, arm, runs)


def test_a_clearing_that_once_recorded_a_name_outside_refuses_again_with_the_other_name_gone(
    tmp_path: Path,
) -> None:
    trial = tmp_path / "trial"
    (trial / PLACE / "worktree").mkdir(parents=True)
    (trial / "harness").mkdir()
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("a file of the user's elsewhere\n")
    os.link(outside, trial / PLACE / "worktree" / "mine.json")
    record = trial / "harness" / "cleared.json"
    with pytest.raises(secured.PlaceNotCleared) as first:
        secured.clear_for_withholding(trial, record)
    assert type(first.value).__name__ == "NameOutsideThePlace"
    outside.unlink()
    try:
        again: Any = secured.clear_for_withholding(trial, record)
    except secured.PlaceNotCleared as exc:
        again = exc
    assert type(again).__name__ == "NameOutsideThePlace", "the trial was cleared as any other"
    assert (again.files, again.names) == (1, 1)
    assert (trial / PLACE / "worktree" / "mine.json").is_file()


def test_a_kill_before_a_name_outside_was_named_on_the_ledger_still_stops_the_round_on_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    outside = rig.root / "elsewhere.txt"
    outside.write_text("a file of the user's elsewhere\n")

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        os.link(outside, work / "worktree" / "mine.json")

    naming = runner._name_the_stop

    def killed(*_given: Any) -> None:  # noqa: ANN401
        raise Killed

    monkeypatch.setattr(runner, "_name_the_stop", killed)
    arm = StandInArm(left=leave)
    with pytest.raises(Killed):
        _run(rig, runs, arm)
    monkeypatch.setattr(runner, "_name_the_stop", naming)
    assert _kinds(rig) == ["started", "moving"]
    # The other name is gone before the round is started again.
    outside.unlink()
    again = _run(rig, runs, arm, resume=True)
    assert _why(again) == OUTSIDE, "the trial was recorded as if no name outside had been found"
    assert _kinds(rig) == ["started", "moving", f"stopped:{OUTSIDE}"]
    assert _trial_lines(rig) == 0 and len(_left(rig)) == 1


# -- a stop on what may be an exposure bars a once-more, a harness re-run included ----------------

UNREADABLE = {**SCORED, "passed": "yes"}


def _superseded_and_its_re_run(rig: Rig) -> tuple[RunSet, Path]:
    """A harness trial run once more: a run set of the superseded draw, and the re-run's own."""
    calls = [0]

    def score(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
        calls[0] += 1
        return dict(UNREADABLE if calls[0] == 1 else SCORED)

    status, _ = run_round(
        rig.inputs(trials=1), driver=rig.driver(), scorer=score, sleep=lambda _: None
    )
    assert status == "done"
    summary = json.loads((rig.root / "out" / ROUND_RECORD).read_bytes())
    place = withheld_root(rig.made.store, "control") / HARNESS_ROUNDS / str(summary["round"])
    lines = [json.loads(x) for x in (place / "ledger.jsonl").read_text().splitlines()]
    (excluded,) = [x for x in lines if x["kind"] == "excluded"]
    assembled = [x for x in lines if x["kind"] == "assembled"][-1]
    superseded, rerun = Path(excluded["run_dir"]), Path(assembled["run_dir"])
    for run_dir in (superseded, rerun):
        _installed(run_dir)
    one = rig.root / "out" / "trials" / "0000.runs.json"
    trial = RunSet.model_validate_json(one.read_bytes()).trials[0]
    by_hand = {"format": 1, "trials": [{"run_dir": str(superseded), "trial": trial.trial}]}
    return RunSet.model_validate_json(json.dumps(by_hand)), one


@pytest.mark.parametrize("stop", [OUTSIDE, "held_out_seen"])
def test_a_trial_stopped_on_what_may_be_an_exposure_is_not_run_once_more_after_a_harness_re_run(
    rig: Rig, stop: str
) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    earlier = rig.root / "raw"
    outside = rig.root / "elsewhere.txt"
    outside.write_text("a file of the user's elsewhere\n")

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        if stop == OUTSIDE:
            os.link(outside, work / "worktree" / "mine.json")

    first = _run(rig, earlier_runs, StandInArm(left=leave), out=earlier)
    if stop == OUTSIDE:
        assert _why(first) == OUTSIDE, getattr(first, "context", first)
        # A person has looked, and taken the trial and its record of work away.
        shutil.move(str(_left(rig)[0]), str(rig.root / "aside"))
        for record in _records_of_work(rig):
            record.unlink()
    else:
        # The stop's line as the round writes it for a session whose stream showed a canary,
        # set down by hand on a round that ran: only what the link reads is under test.
        assert not isinstance(first, BaseException), getattr(first, "context", first)
        line = {"kind": "stopped", "index": 0, "session": 1, "because": stop}
        with (earlier / "ledger.jsonl").open("a") as ledger:
            ledger.write(json.dumps(line, sort_keys=True) + "\n")
    assert _kinds(rig)[-1] == f"stopped:{stop}"
    arm = StandInArm()
    again = _run(
        rig,
        RunSet.model_validate_json(one.read_bytes()),
        arm,
        out=rig.root / "again",
        rerun_of=earlier,
        replaces=replaced_run(one),
    )
    assert isinstance(again, BaselineError), "the trial was given to the raw arm once more"
    assert (_why(again), again.context.get("why")) == ("rerun_refused", "stop_not_rerun")
    assert arm.calls == []
