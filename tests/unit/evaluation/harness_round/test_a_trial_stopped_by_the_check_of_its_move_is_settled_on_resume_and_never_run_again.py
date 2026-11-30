"""A trial stopped by the check of its move is settled on resume, and never run again.

Before a raw trial's directory is moved out of the work root it is cleared, and once it is
moved the roots later sessions hold out and the register are read. A round stops where any of
the three fails (``place_not_cleared``, ``withheld_file_unsure``, ``register_unreadable``). The
cause often lies beside the trial, not in it; and where the trial was already scored, running
it once more would be a second draw after a score exists. So none of the three is a stop a
trial is run once more for. Instead a resume of the round, once a person has removed the cause,
makes the clearing, the move where it was not made, and the check again: clean, the trial is
recorded from the files it was scored from, once; still unclean, the round stops under the same
name again and nothing is lost.

A session that was no trial (the usage limit ended it, or a kill) and whose place the check
stopped on is settled the same way, and its entry then goes on as it would have: such a session
was never scored, so the one that follows is the entry's first.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import steps
from round_rig import PRICES, Rig, StandInArm, make_rig, setup_for
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _baseline,
    _client_tree,
    _first_place,
    _next_place,
    _raw,
    _score,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    WiredThenKilled,
    _incidents,
    _unsure,
)
from test_the_two_arms_wait_for_the_usage_limit_alike_and_count_a_pair_once import _installed

from physgate.evaluation.baseline import runner, secured
from physgate.evaluation.baseline.audit import audit_raw
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits, RunSet, run_baseline
from physgate.evaluation.harness_round import RoundError, run_round
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE, WORKING, role_root, withheld_root, work_root

UNSURE = "withheld_file_unsure"
#: After the stand-in usage limit's reset.
LATER = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _lines(rig: Rig) -> list[dict[str, Any]]:
    (ledger,) = (rig.root / "raw").glob("ledger.jsonl")
    return steps(json.loads(line) for line in ledger.read_text().splitlines())


def _kinds(rig: Rig) -> list[str]:
    """The entry's ledger lines by kind, a stop with its name."""
    lines = [x for x in _lines(rig) if x.get("index") == 0]
    return [f"stopped:{x['because']}" if x["kind"] == "stopped" else x["kind"] for x in lines]


def _trial_lines(rig: Rig) -> int:
    """How many trial lines the round's records hold, protected and visible together."""
    files = [*_baseline(rig).glob("*/trials.jsonl"), *(rig.root / "raw").glob("trials.jsonl")]
    return sum(len(f.read_text().splitlines()) for f in files)


def _left(rig: Rig) -> list[Path]:
    return sorted(p.parent for p in work_root(rig.made.store, "control").glob(f"*/{PLACE}"))


def _records_of_work(rig: Rig) -> list[str]:
    root = role_root(rig.made.store, "control")
    return sorted(p.name for p in root.iterdir() if p.name.endswith(WORKING))


def _planted(rig: Rig) -> Path:
    return withheld_root(rig.made.store, "control") / "planted"


def _plants(rig: Rig) -> Any:  # noqa: ANN401 - what a session leaves
    """A link beside the trial beneath the withheld root, where no clearing of it reaches."""

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        _planted(rig).mkdir()
        (_planted(rig) / "x").symlink_to(work)

    return leave


def _settled_once(rig: Rig, arm: StandInArm, runs: RunSet, *, sessions: int = 1) -> None:
    """The round ended with the entry recorded once, nothing left, and the store goes on."""
    assert len(arm.calls) == sessions, "the trial was given to the raw arm again"
    kinds = _kinds(rig)
    assert kinds.count("recorded") == 1 and kinds[-1] == "recorded", kinds
    assert _trial_lines(rig) == 1
    assert _left(rig) == [] and _records_of_work(rig) == []
    assert _unsure(rig) == []
    # What the record audit derives again from the round's files is what the round recorded.
    found = audit_raw(
        store=rig.made.store,
        role="control",
        version=rig.made.version,
        runs=runs,
        out=rig.root / "raw",
        prices=load_price_sheet(PRICES),
        score=_score,
    )
    assert found == [], found


def test_a_scored_trial_stopped_once_it_was_moved_is_recorded_on_resume_and_not_run_again(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig))
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    assert _kinds(rig) == ["started", "moving", f"stopped:{UNSURE}"]
    # Moved, its record of work kept; the cause still there: the same stop again, nothing lost.
    assert _left(rig) == [] and len(_records_of_work(rig)) == 1
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), "the resume went on over a store that halts sessions"
    assert again.context["refused_because"] == UNSURE, again.context
    assert _kinds(rig) == ["started", "moving", f"stopped:{UNSURE}"]
    assert _trial_lines(rig) == 0 and len(_records_of_work(rig)) == 1
    # A person removes the cause: the resume makes the check again and records the trial.
    shutil.rmtree(_planted(rig))
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    assert _kinds(rig) == ["started", "moving", f"stopped:{UNSURE}", "stop_cleared", "recorded"]
    _settled_once(rig, arm, runs)
    after = _next_place(rig)
    assert not isinstance(after, RoundError), after.context
    assert _incidents(rig) == []
    # Started once more, the round that ended says so and does nothing else.
    assert not isinstance(_raw(rig, runs, arm, resume=True), BaselineError)
    assert _trial_lines(rig) == 1 and len(arm.calls) == 1


def test_a_scored_trial_stopped_before_it_was_moved_is_cleared_moved_and_recorded_on_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    walked = secured._found

    def too_many(_top: int) -> list[Any]:
        raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))

    monkeypatch.setattr(secured, "_found", too_many)
    arm = StandInArm()
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == "place_not_cleared"
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError)
    assert again.context["refused_because"] == "place_not_cleared", again.context
    assert _kinds(rig) == ["started", "moving", "stopped:place_not_cleared"]
    # Still where it ran, with its record of work, never withheld uncleared.
    assert len(_left(rig)) == 1 and not list(_baseline(rig).glob(f"*/*/{PLACE}"))
    monkeypatch.setattr(secured, "_found", walked)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    (moved,) = _baseline(rig).glob(f"*/*/{PLACE}")
    assert sorted(p.name for p in (moved / "session" / "bin").iterdir()) == ["python3"]
    _settled_once(rig, arm, runs)


def test_a_scored_trial_stopped_on_a_register_that_did_not_read_is_recorded_once_it_reads(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    too_deep = _baseline(rig) / "planted"

    def leave(work: Path, _harness: Path) -> None:
        too_deep.joinpath(*["d"] * (exposure.MOST_DEPTH + 1)).mkdir(parents=True)
        _client_tree(work)

    arm = StandInArm(left=leave)
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError)
    assert raw.context["refused_because"] == "register_unreadable"
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError)
    # Before the entry is reached: the round's own start reads the register, and is refused.
    assert again.context["refused_because"] == "register_unreadable", again.context
    assert _trial_lines(rig) == 0 and len(_records_of_work(rig)) == 1
    shutil.rmtree(too_deep)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    _settled_once(rig, arm, runs)


def test_a_visible_trial_stopped_once_it_was_moved_is_recorded_on_resume(rig: Rig) -> None:
    status, summary = run_round(
        rig.inputs(tiers=("visible",), trials=1, tasks=1, seed_base=1, order_seed=1124),
        driver=rig.driver(),
        scorer=_score,
        sleep=lambda _: None,
    )
    assert status == "done", summary
    runs = RunSet.model_validate_json(next((rig.root / "out").glob("**/*runs.json")).read_bytes())
    for entry in runs.trials:
        _installed(Path(entry.run_dir))
    arm = StandInArm(left=_plants(rig))
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    assert len(list((rig.root / "raw").glob(f"work/*/{PLACE}"))) == 1
    shutil.rmtree(_planted(rig))
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    _settled_once(rig, arm, runs)


def test_a_kill_between_the_clean_check_and_the_record_leaves_one_line_on_the_next_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig))
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    shutil.rmtree(_planted(rig))
    recording = runner._record_line

    def killed(*_given: Any) -> None:  # noqa: ANN401
        raise Killed

    monkeypatch.setattr(runner, "_record_line", killed)
    try:
        ended = _raw(rig, runs, arm, resume=True)
    except Killed:
        ended = None
    assert ended is None, getattr(ended, "context", ended)
    # The check read clean and the record of work is gone; the trial's line is not written yet.
    assert _records_of_work(rig) == [] and _trial_lines(rig) == 0
    monkeypatch.setattr(runner, "_record_line", recording)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    assert _kinds(rig).count("stop_cleared") == 1
    _settled_once(rig, arm, runs)


def test_a_session_the_usage_limit_ended_whose_place_stopped_the_round_runs_as_it_would_have(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig), limited={1: 1794572400})
    raw = _raw(rig, runs, arm, now=lambda: LATER)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    assert _kinds(rig) == ["started", "limit", f"stopped:{UNSURE}"]
    shutil.rmtree(_planted(rig))
    arm.left = None
    raw = _raw(rig, runs, arm, resume=True, now=lambda: LATER)
    assert not isinstance(raw, BaselineError), raw.context
    # The limited session was no trial and was never scored: the entry's own session follows.
    assert _kinds(rig) == [
        "started",
        "limit",
        f"stopped:{UNSURE}",
        "stop_cleared",
        "started",
        "moving",
        "recorded",
    ]
    _settled_once(rig, arm, runs, sessions=2)


def test_a_killed_session_whose_place_stopped_the_round_is_settled_and_the_entry_runs(
    rig: Rig,
) -> None:
    runs = _first_place(rig)

    class HeldThenKilled(WiredThenKilled):
        """Killed while its session is still held: the round is never told it left its hold."""

        def __call__(self, task: Any, setup: Any, work: Path, **how: Any) -> Any:  # noqa: ANN401
            return super().__call__(task, replace(setup, before_release=None), work, **how)

    arm = HeldThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    # Killed before its session left the hold it is spawned in: it ran nothing, so what the
    # store holds is not its doing: no line of the ledger says it left, it has no process
    # facts, and its stream is empty. One that ran is stopped for good where the store does
    # not read clean (the withheld-file halt's rows).
    (left,) = _left(rig)
    (left / PLACE / "session" / "process.json").unlink()
    (left / PLACE / "session" / "stdout.jsonl").write_text("")
    _planted(rig).mkdir()
    (_planted(rig) / "x").symlink_to(rig.root)
    raw = _raw(rig, runs, arm, resume=True)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    assert _kinds(rig) == ["started", "killed", f"stopped:{UNSURE}"]
    shutil.rmtree(_planted(rig))
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    assert _kinds(rig)[3:] == ["stop_cleared", "started", "moving", "recorded"]
    assert len(arm.calls) == 2 and _trial_lines(rig) == 1
    assert _left(rig) == [] and _records_of_work(rig) == []


def test_an_entry_stopped_for_its_pair_stays_stopped_though_its_move_s_check_failed_too(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig), answered={1: "claude-other-1"})
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError)
    assert _kinds(rig) == ["started", "stopped:pair"]
    shutil.rmtree(_planted(rig))
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError)
    assert again.context["refused_because"] == "entry_stopped", again.context
    assert again.context["because"] == "pair"
    assert len(arm.calls) == 1 and _trial_lines(rig) == 0


def test_a_stop_for_the_pair_after_a_settled_stop_is_still_one_a_trial_is_run_once_more_for(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig), limited={1: 1794572400}, answered={2: "claude-other-1"})
    raw = _raw(rig, runs, arm, now=lambda: LATER)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    shutil.rmtree(_planted(rig))
    arm.left = None
    raw = _raw(rig, runs, arm, resume=True, now=lambda: LATER)
    assert isinstance(raw, BaselineError), "another model's answer was recorded"
    assert raw.context["refused_because"] == "pair_differs", raw.context
    # After the pair's stop, the check after its move, kept clean for its once more.
    assert _kinds(rig)[2:] == [
        f"stopped:{UNSURE}",
        "stop_cleared",
        "started",
        "stopped:pair",
        "left_surveyed",
    ]
    # In its own round it stays stopped; as a new round of its one entry it runs once more.
    again = _raw(rig, runs, arm, resume=True, now=lambda: LATER)
    assert isinstance(again, BaselineError)
    assert (again.context["refused_because"], again.context["because"]) == ("entry_stopped", "pair")
    once = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), once.context
    assert once.rerun_of is not None and once.rerun_of["because"] == "stopped:pair"


def _once_more(rig: Rig, runs: RunSet) -> Any:  # noqa: ANN401
    try:
        return run_baseline(
            store=rig.made.store,
            role="control",
            version=rig.made.version,
            runs=runs,
            out=rig.root / "raw-once-more",
            setup_for=setup_for,
            score=_score,
            prices=load_price_sheet(PRICES),
            arm=StandInArm(),
            sleep=lambda _s: None,
            rerun_of=rig.root / "raw",
        )
    except BaselineError as exc:
        return exc


def test_a_trial_stopped_by_the_check_of_its_move_is_never_run_once_more_as_a_new_round(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig))
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    # A person removes the cause, and the record of work by hand besides: still no second draw.
    shutil.rmtree(_planted(rig))
    for name in _records_of_work(rig):
        (role_root(rig.made.store, "control") / name).unlink()
    once = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a scored trial was given to the raw arm once more"
    assert (once.context["refused_because"], once.context["why"]) == (
        "rerun_refused",
        "stop_not_rerun",
    )
    # Its own round's resume still records it, from the files it was scored from.
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    _settled_once(rig, arm, runs)


def test_a_limited_session_s_entry_still_waits_for_the_reset_once_its_stop_is_settled(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=_plants(rig), limited={1: 1794572400})
    before = datetime(2026, 11, 13, 10, 0, tzinfo=UTC)
    raw = _raw(rig, runs, arm, now=lambda: before)
    assert isinstance(raw, BaselineError) and raw.context["refused_because"] == UNSURE
    shutil.rmtree(_planted(rig))
    waits: Any = None
    try:
        waits = _raw(rig, runs, arm, resume=True, now=lambda: before)
    except RoundWaits as exc:
        waits = exc
    assert isinstance(waits, RoundWaits), getattr(waits, "context", waits)
    assert waits.status == "waiting_for_limit"
    assert _kinds(rig) == ["started", "limit", f"stopped:{UNSURE}", "stop_cleared"]
    assert len(arm.calls) == 1 and _left(rig) == [] and _records_of_work(rig) == []
