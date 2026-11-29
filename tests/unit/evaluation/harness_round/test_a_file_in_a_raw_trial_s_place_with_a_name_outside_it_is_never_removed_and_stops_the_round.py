"""A file in a raw trial's place that has a name outside it is never removed; the round stops.

The withheld-file tripwire exists because a read is judged by the name it is given: a file a
session is withheld, with a second name in the session's own place, can be read there. Such a
file keeps two names for as long as nobody removes one, and every later session of the store
halts on it. So the clearing that makes a trial's directory acceptable before it is moved must
not remove the name in the place: that would leave the withheld file with its one name again,
and nothing for the tripwire or a person to find afterwards.

A file whose names all lie inside the trial's directory is removed as before. One with a name
outside it is recorded as found and left; nothing else is changed in that walk; the round stops
under a stop of its own, before the move, the trial left in the work root with its record of
work. That stop is never one a trial is run once more for, whatever stopped the entry first, and
a resume does not clear it away.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from round_rig import PRICES, Rig, StandInArm, make_rig, setup_for
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _baseline,
    _first_place,
    _next_place,
    _raw,
    _score,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    WiredThenKilled,
    _ledger,
)
from test_the_two_arms_wait_for_the_usage_limit_alike_and_count_a_pair_once import _installed

from physgate.evaluation.baseline import secured
from physgate.evaluation.baseline.runner import BaselineError, RunSet, run_baseline
from physgate.evaluation.baseline.secured import CLEARED
from physgate.evaluation.harness_round import RoundError, run_round
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.tiers.store import PLACE, WORKING, role_root, work_root
from physgate.hooks import withheld

#: The stop's name, and the kind its entries are recorded under.
OUTSIDE = "name_outside_the_place"
WORDS = "a file of the user's elsewhere\n"


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _tree(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A trial's directory, a file elsewhere, and where the trial's record of the clearing is."""
    trial = tmp_path / "trial"
    (trial / PLACE / "worktree").mkdir(parents=True)
    (trial / "harness").mkdir()
    outside = tmp_path / "elsewhere.txt"
    outside.write_text(WORDS)
    return trial, outside, trial / "harness" / CLEARED


def _recorded(record: Path) -> list[dict[str, Any]]:
    assert record.is_file(), "what was found was not recorded in the harness's directory"
    entries: list[dict[str, Any]] = json.loads(record.read_bytes())["cleared"]
    return entries


def _cleared_or_refused(trial: Path, record: Path) -> secured.PlaceNotCleared | int:
    try:
        return secured.clear_for_withholding(trial, record)
    except secured.PlaceNotCleared as exc:
        return exc


def test_a_name_of_a_file_elsewhere_is_left_and_recorded_and_nothing_else_is_changed(
    tmp_path: Path,
) -> None:
    trial, outside, record = _tree(tmp_path)
    here = trial / PLACE / "worktree"
    os.link(outside, here / "mine.json")
    (here / "link").symlink_to(tmp_path)
    got = _cleared_or_refused(trial, record)
    assert not isinstance(got, int), "the name in the place was removed: the file has one again"
    assert type(got).__name__ == "NameOutsideThePlace", got
    # The file keeps both names, for the tripwire and a person to find.
    assert os.stat(outside).st_nlink == 2
    assert (here / "mine.json").read_text() == WORDS
    assert _recorded(record) == [
        {"inside": 1, "kind": OUTSIDE, "names": 2, "path": f"{PLACE}/worktree/mine.json"}
    ]
    # Nothing of the walk that found it is changed: the trial is a person's to look at as left.
    assert (here / "link").is_symlink()
    # Said by count, never by path.
    assert str(tmp_path) not in str(got) and "mine.json" not in str(got)
    assert withheld.survey_found([str(trial)])[1] != []


def test_two_names_inside_and_a_third_outside_leave_all_three(tmp_path: Path) -> None:
    trial, outside, record = _tree(tmp_path)
    here = trial / PLACE / "worktree"
    os.link(outside, here / "a.txt")
    os.link(outside, here / "b.txt")
    (here / "one.txt").write_text("one\n")
    os.link(here / "one.txt", here / "two.txt")
    got = _cleared_or_refused(trial, record)
    assert not isinstance(got, int), "names of a file with a name elsewhere were removed"
    assert os.stat(outside).st_nlink == 3
    assert {(e["path"], e["kind"], e["names"], e["inside"]) for e in _recorded(record)} == {
        (f"{PLACE}/worktree/a.txt", OUTSIDE, 3, 2),
        (f"{PLACE}/worktree/b.txt", OUTSIDE, 3, 2),
    }
    assert (getattr(got, "files", None), getattr(got, "names", None)) == (1, 2)
    # The pair that lies inside whole is not removed either, in a walk that found a name outside.
    assert os.stat(here / "one.txt").st_nlink == 2


def test_a_file_whose_names_all_lie_inside_is_removed_though_one_lies_in_a_closed_directory(
    tmp_path: Path,
) -> None:
    trial, _outside, record = _tree(tmp_path)
    here = trial / PLACE / "worktree"
    closed = here / "closed"
    closed.mkdir()
    (here / "one.txt").write_text("one\n")
    os.link(here / "one.txt", closed / "two.txt")
    closed.chmod(0o000)
    # The first walk cannot see the name in the closed directory: it is no name outside.
    got = _cleared_or_refused(trial, record)
    assert got == 3, got
    assert not os.path.lexists(here / "one.txt") and not os.path.lexists(closed / "two.txt")
    assert [(e["path"], e["kind"]) for e in _recorded(record)] == [
        (f"{PLACE}/worktree/closed", "directory_closed"),
        (f"{PLACE}/worktree/closed/two.txt", "other_names"),
        (f"{PLACE}/worktree/one.txt", "other_names"),
    ]
    assert withheld.survey_found([str(trial)])[1] == []


def test_a_name_of_a_file_elsewhere_in_a_closed_directory_is_found_once_it_is_opened(
    tmp_path: Path,
) -> None:
    trial, outside, record = _tree(tmp_path)
    closed = trial / PLACE / "worktree" / "closed"
    closed.mkdir()
    os.link(outside, closed / "mine.json")
    closed.chmod(0o000)
    got = _cleared_or_refused(trial, record)
    assert not isinstance(got, int), "the name in the place was removed: the file has one again"
    assert type(got).__name__ == "NameOutsideThePlace", got
    assert os.stat(outside).st_nlink == 2
    assert stat.S_IMODE(os.stat(closed).st_mode) & 0o700 == 0o700
    assert [(e["path"], e["kind"]) for e in _recorded(record)] == [
        (f"{PLACE}/worktree/closed", "directory_closed"),
        (f"{PLACE}/worktree/closed/mine.json", OUTSIDE),
    ]


def _left(rig: Rig) -> list[Path]:
    """The trials still in the store's work root."""
    return sorted(p.parent for p in work_root(rig.made.store, "control").glob(f"*/{PLACE}"))


def _stops(rig: Rig, out: str = "raw") -> list[str]:
    (ledger,) = (rig.root / out).glob("ledger.jsonl")
    lines = [json.loads(line) for line in ledger.read_text().splitlines()]
    return [str(x["because"]) for x in lines if x["kind"] == "stopped"]


def _removed_by_a_person(rig: Rig) -> None:
    """The trial left in the work root and its record of work, removed by hand."""
    for trial in _left(rig):
        shutil.rmtree(trial)
    for record in role_root(rig.made.store, "control").iterdir():
        if record.name.endswith(WORKING):
            record.unlink()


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


def _named_in_the_place(outside: Path) -> Callable[[Path, Path], None]:
    """What a session leaves: a second name, in its own worktree, of the file ``outside``."""

    def leave(work: Path, _harness: Path) -> None:
        (work / "worktree").mkdir(exist_ok=True)
        os.link(outside, work / "worktree" / "mine.json")

    return leave


def _withheld_elsewhere(rig: Rig) -> Path:
    outside = rig.root / "elsewhere.txt"
    outside.write_text(WORDS)
    return outside


def test_a_protected_trial_with_a_name_of_a_file_elsewhere_stops_the_round_before_it_is_moved(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    outside = _withheld_elsewhere(rig)
    arm = StandInArm(left=_named_in_the_place(outside))
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError), "the round went on, the file's second name removed"
    assert raw.context["refused_because"] == OUTSIDE, raw.context
    assert raw.context["found"] == "1"
    assert str(rig.root) not in str(raw) and "mine.json" not in str(raw)
    assert os.stat(outside).st_nlink == 2
    assert _stops(rig) == [OUTSIDE]
    (stop,) = [x for x in _ledger(rig) if x["kind"] == "stopped"]
    assert stop["found"] == 1 and "path" not in stop
    # Left where it ran, with its record of work: never withheld, and nothing starts beside it.
    assert not list(_baseline(rig).glob(f"*/*/{PLACE}"))
    (trial,) = _left(rig)
    assert (trial / PLACE / "worktree" / "mine.json").read_text() == WORDS
    assert [e["kind"] for e in _recorded(trial / "harness" / CLEARED)] == [OUTSIDE]
    after = _next_place(rig)
    assert isinstance(after, RoundError) and after.context["refused_because"] == "work_left"
    # A resume does not clear it away, nor once a person has removed the name in the place.
    for _ in range(2):
        again = _raw(rig, runs, arm, resume=True)
        assert isinstance(again, BaselineError)
        assert again.context["refused_because"] == "entry_stopped", again.context
        assert again.context["because"] == OUTSIDE
        assert _left(rig) == [trial]
        (trial / PLACE / "worktree" / "mine.json").unlink(missing_ok=True)
    assert len(arm.calls) == 1
    # And it is never run once more: it may be an exposure.
    _removed_by_a_person(rig)
    once = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a trial that may have read a withheld file ran again"
    assert (once.context["refused_because"], once.context["why"]) == (
        "rerun_refused",
        "stop_not_rerun",
    )


def test_an_entry_stopped_for_its_pair_first_is_not_run_once_more_either(rig: Rig) -> None:
    runs = _first_place(rig)
    outside = _withheld_elsewhere(rig)
    arm = StandInArm(
        answered={1: "claude-other-1"},
        left=_named_in_the_place(outside),
    )
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError)
    # The pair's stop was named first, and is one a trial is run once more for; the name outside
    # is named too, and is what the round says it stopped on.
    assert raw.context["refused_because"] == OUTSIDE, raw.context
    assert _stops(rig) == ["pair", OUTSIDE]
    assert os.stat(outside).st_nlink == 2
    assert len(_left(rig)) == 1
    _removed_by_a_person(rig)
    once = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a trial that may have read a withheld file ran again"
    assert (once.context["refused_because"], once.context["why"]) == (
        "rerun_refused",
        "stop_not_rerun",
    )


def test_a_visible_trial_with_a_name_of_a_file_elsewhere_stops_the_round_before_it_is_moved(
    rig: Rig,
) -> None:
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
    outside = _withheld_elsewhere(rig)
    arm = StandInArm(left=_named_in_the_place(outside))
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError), "the round went on, the file's second name removed"
    assert raw.context["refused_because"] == OUTSIDE, raw.context
    assert os.stat(outside).st_nlink == 2
    assert _stops(rig) == [OUTSIDE]
    assert not list((rig.root / "raw").glob(f"work/*/{PLACE}"))
    assert len(_left(rig)) == 1


def test_a_killed_session_s_place_with_a_name_of_a_file_elsewhere_stops_its_resume(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    outside = _withheld_elsewhere(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (trial,) = _left(rig)
    os.link(outside, trial / PLACE / "worktree" / "mine.json")
    raw = _raw(rig, runs, arm, resume=True)
    assert isinstance(raw, BaselineError), "the resume went on, the file's second name removed"
    assert raw.context["refused_because"] == OUTSIDE, raw.context
    assert os.stat(outside).st_nlink == 2
    assert _stops(rig) == [OUTSIDE]
    assert _left(rig) == [trial]
    assert len(arm.calls) == 1
