"""A protected raw trial leaves the withheld-file tripwire clean for every later session.

A protected trial's whole directory is moved beneath the role's withheld root once it is
recorded, and that root is held out from every later session of the store, harness and raw alike.
Each session's sentinel surveys its held-out roots at its start and before its attempt is
committed, and takes anything there that is not a directory it can list or a regular file with one
name as a file it cannot be sure of: every call of the session is refused, and the run halts on
the incident ``withheld_file_unsure``. A real raw session's place holds such entries by
construction (its ``bin`` holds a link to each program of the recorded tool environment), and a
session can make more itself, as deep as it likes. So the runner clears the trial's directory
before it withholds it, recording what it changed in the harness's directory of the trial; and
once it is withheld, surveys the store's held-out roots and reads the register itself, stopping
the round under its own name, its record of work kept, where either is not clean.

Both arms on the rig: the harness round's real driver and loop, whose stand-in session runs the
tripwire before its commit as the dispatcher does; the raw trial the baseline's own runner with
the stand-in arm, whose session's place is wired to a recorded tool environment by the real
wiring, and whose start is surveyed as its sentinel's first check surveys it.
"""

from __future__ import annotations

import errno
import json
import os
import socket
import stat
from pathlib import Path
from typing import Any

import pytest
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
from test_the_two_arms_wait_for_the_usage_limit_alike_and_count_a_pair_once import _installed

from physgate.evaluation.baseline import runner, secured
from physgate.evaluation.baseline.runner import BaselineError, RunSet, run_baseline
from physgate.evaluation.baseline.secured import CLEARED
from physgate.evaluation.harness_round import ROUND_RECORD, RoundError, run_round
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms.compare import harness_total
from physgate.evaluation.per_role.arms.raw import RawSetup
from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE, withheld_root
from physgate.evaluation.tiers.task import Task
from physgate.hooks import withheld
from physgate.orchestrator.events import Incident, read_events
from physgate.orchestrator.run_config import load_run_config
from physgate.orchestrator.tool_environment import wire_session

#: The programs the stand-in arm's recorded environment gives every session by name.
PROGRAMS = ("avrsim", "pio", "platformio")


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _held_out(rig: Rig) -> tuple[str, ...]:
    """The held-out roots every later harness session of the store is installed with."""
    run = min(rig.run_root.glob("**/run.json"))
    return tuple(load_run_config(run).held_out)


def _unsure(rig: Rig) -> list[tuple[str, str]]:
    """What the tripwire finds over those roots now."""
    return withheld.survey_found(_held_out(rig))[1]


def _incidents(rig: Rig) -> list[str]:
    """Every incident's cause in every harness run of the run root."""
    causes: list[str] = []
    for log in sorted(rig.run_root.glob("**/events.jsonl")):
        causes += [str(e.cause) for e in read_events(log) if isinstance(e, Incident)]
    return causes


def _trial(rig: Rig) -> Path:
    (trial,) = [p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}")]
    return trial


def _cleared(trial: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = json.loads((trial / "harness" / CLEARED).read_bytes())[
        "cleared"
    ]
    return entries


def _ledger(rig: Rig) -> list[dict[str, Any]]:
    (ledger,) = (rig.root / "raw").glob("**/ledger.jsonl")
    return [json.loads(line) for line in ledger.read_text().splitlines()]


def test_the_next_place_and_its_raw_pair_start_clean_once_a_held_out_raw_trial_is_withheld(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = StandInArm(left=lambda work, _harness: _client_tree(work))
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, BaselineError), raw.context
    assert arm.surveyed == [[]]
    after = _next_place(rig)
    assert not isinstance(after, RoundError), after.context
    # The next place's session ends with nothing for its tripwire to be unsure of: no incident.
    assert _incidents(rig) == []
    assert after[0] == "done", after
    assert _unsure(rig) == []
    trial = _trial(rig)
    # The session's own bin as the wiring made it: a launcher for the interpreter, the rest gone.
    assert sorted(p.name for p in (trial / PLACE / "session" / "bin").iterdir()) == ["python3"]
    links = [e for e in _cleared(trial) if e["kind"] == "link"]
    assert sorted(e["path"] for e in links) == [f"{PLACE}/session/bin/{p}" for p in PROGRAMS]
    assert all(e["target"].endswith(f"/bin/{Path(e['path']).name}") for e in links)
    # And the raw pair of that place: its session starts on roots the tripwire finds clean.
    runs = RunSet.model_validate_json(Path(after[1]["trial"]["runs"]).read_bytes())
    for entry in runs.trials:
        _installed(Path(entry.run_dir))
    second = run_baseline(
        store=rig.made.store,
        role="control",
        version=rig.made.version,
        runs=runs,
        out=rig.root / "raw-2",
        setup_for=setup_for,
        score=_score,
        prices=load_price_sheet(PRICES),
        arm=arm,
        sleep=lambda _s: None,
    )
    assert second is not None
    assert arm.surveyed == [[], []]
    assert _unsure(rig) == []


def _sock(where: Path) -> bool:
    """Bind a socket at ``where``; ``False`` where the platform's bound on its path refuses it."""
    here = Path.cwd()
    os.chdir(where.parent)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as made:
            made.bind(where.name)
    except OSError:
        return False
    finally:
        os.chdir(here)
    return True


def test_what_a_session_made_itself_deep_in_its_place_is_cleared_and_recorded(rig: Rig) -> None:
    runs = _first_place(rig)
    outside = rig.root / "outside.txt"
    outside.write_text("a file of the user's elsewhere\n")
    made: dict[str, bool] = {}

    def leave(work: Path, _harness: Path) -> None:
        deep = work / "worktree" / "a" / "b" / "c" / "d" / "e" / "f" / "g" / "h"
        deep.mkdir(parents=True)
        (deep / "root").symlink_to("/")
        (deep / "gone").symlink_to(work / "nothing-here")
        os.mkfifo(deep / "pipe")
        made["socket"] = _sock(deep / "s")
        (deep / "one.txt").write_text("one\n")
        os.link(deep / "one.txt", deep / "two.txt")
        os.link(outside, deep / "outside.txt")
        closed = work / "worktree" / "closed"
        (closed / "inner").mkdir(parents=True)
        (closed / "inner" / "up").symlink_to("..")
        (closed / "inner").chmod(0o000)
        closed.chmod(0o500)
        unsearchable = work / "session" / "home" / "unsearchable"
        unsearchable.mkdir(parents=True)
        (unsearchable / "kept.txt").write_text("kept\n")
        unsearchable.chmod(0o600)

    raw = _raw(rig, runs, StandInArm(left=leave))
    assert not isinstance(raw, BaselineError), raw.context
    after = _next_place(rig)
    assert not isinstance(after, RoundError), after.context
    assert _incidents(rig) == []
    assert _unsure(rig) == []
    trial = _trial(rig)
    deep = f"{PLACE}/worktree/a/b/c/d/e/f/g/h"
    found = {(e["path"], e["kind"]) for e in _cleared(trial)}
    expected = {
        (f"{deep}/root", "link"),
        (f"{deep}/gone", "link"),
        (f"{deep}/pipe", "fifo"),
        (f"{deep}/one.txt", "other_names"),
        (f"{deep}/two.txt", "other_names"),
        (f"{deep}/outside.txt", "other_names"),
        (f"{PLACE}/worktree/closed", "directory_closed"),
        (f"{PLACE}/worktree/closed/inner", "directory_closed"),
        (f"{PLACE}/worktree/closed/inner/up", "link"),
        (f"{PLACE}/session/home/unsearchable", "directory_closed"),
    }
    if made["socket"]:
        expected.add((f"{deep}/s", "socket"))
    assert expected <= found, sorted(expected - found)
    assert {e["target"] for e in _cleared(trial) if e["path"] == f"{deep}/root"} == {"/"}
    # Every name of a file with another name goes, never copied; the user's file elsewhere has
    # its one name again, and what it holds untouched.
    here = trial / deep
    assert {e["names"] for e in _cleared(trial) if e["kind"] == "other_names"} == {2}
    assert os.stat(outside).st_nlink == 1
    assert outside.read_text() == "a file of the user's elsewhere\n"
    gone = ("root", "gone", "pipe", "s", "one.txt", "two.txt", "outside.txt")
    assert not any(os.path.lexists(here / n) for n in gone)
    assert (
        trial / PLACE / "session" / "home" / "unsearchable" / "kept.txt"
    ).read_text() == "kept\n"
    assert stat.S_IMODE(os.stat(trial / PLACE / "worktree" / "closed").st_mode) & 0o700 == 0o700


class WiredThenKilled(StandInArm):
    """Killed while its first session runs, once its place is wired as a session's is."""

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        if self.calls:
            return super().__call__(task, setup, work, cap=cap, harness=harness)
        self.calls.append((task.id, cap, work))
        (work / "session").mkdir(parents=True)
        (work / "worktree").mkdir()
        temp = work.parent / "temp"
        temp.mkdir()
        wire_session(self._tools(), bin_dir=work / "session" / "bin", temp=temp, taken=("PATH",))
        temp.rmdir()
        # A process that has ended: no such pid runs, and no process runs in its group.
        facts = {"pid": 2**22 + 7, "started": "Thu Jan  1 00:00:00 1970", "session_id": "s-1"}
        (work / "session" / "process.json").write_text(json.dumps(facts))
        (work / "session" / "stdout.jsonl").write_text('{"type": "user"}\n')
        raise Killed


def test_a_killed_session_s_place_is_cleared_when_its_resume_withholds_it(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    # Wired as a session is before it starts: the kill leaves the links in its place.
    (left,) = rig.made.store.glob(f"**/{PLACE}/session/bin")
    assert {p.name for p in left.iterdir() if p.is_symlink()} == set(PROGRAMS)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    after = _next_place(rig)
    assert not isinstance(after, RoundError), after.context
    assert _incidents(rig) == []
    assert _unsure(rig) == []
    trials = sorted(p.parent for p in _baseline(rig).glob(f"*/*/{PLACE}"))
    assert len(trials) == 2
    assert {e["kind"] for e in _cleared(trials[0])} == {"link"}


def test_an_entry_the_clearing_does_not_reach_stops_the_round_under_its_own_name(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    planted = withheld_root(rig.made.store, "control") / "planted"

    def leave(work: Path, _harness: Path) -> None:
        # Beside the trial, where no clearing of it reaches: as a stray process might leave one.
        _client_tree(work)
        planted.mkdir()
        (planted / "x").symlink_to(work)

    raw = _raw(rig, runs, StandInArm(left=leave))
    assert isinstance(raw, BaselineError), "the round went on over a store that halts sessions"
    assert raw.context["refused_because"] == "withheld_file_unsure", raw.context
    assert raw.context["found"] == "1"
    # Said by count and kind, never by path.
    assert str(rig.made.store) not in str(raw) and "planted" not in str(raw)
    stopped = [x for x in _ledger(rig) if x["kind"] == "stopped"]
    assert [x["because"] for x in stopped] == ["withheld_file_unsure"]
    # The trial is withheld, its record of work kept: nothing starts on the store until a person
    # has looked.
    assert _trial(rig).is_dir()
    after = _next_place(rig)
    assert isinstance(after, RoundError), "a place started on a store that halts its sessions"
    assert after.context["refused_because"] == "work_left", after.context
    assert _incidents(rig) == []


def test_a_register_the_withheld_trial_leaves_unreadable_stops_the_round(rig: Rig) -> None:
    runs = _first_place(rig)

    def leave(work: Path, _harness: Path) -> None:
        # Directories only, which the tripwire accepts; deeper than the register's walk reads.
        too_deep = _baseline(rig) / "planted"
        too_deep.joinpath(*["d"] * (exposure.MOST_DEPTH + 1)).mkdir(parents=True)
        _client_tree(work)

    raw = _raw(rig, runs, StandInArm(left=leave))
    assert isinstance(raw, BaselineError), "the round went on over a register no place can read"
    assert raw.context["refused_because"] == "register_unreadable", raw.context
    assert [x["because"] for x in _ledger(rig) if x["kind"] == "stopped"] == ["register_unreadable"]
    assert _unsure(rig) == []


def test_a_visible_raw_trial_is_cleared_as_a_protected_one_and_moved_beneath_its_round(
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
    raw = _raw(rig, runs, StandInArm())
    assert not isinstance(raw, BaselineError), raw.context
    (moved,) = (rig.root / "raw").glob(f"work/*/{PLACE}")
    # Beneath the round's own directory, which every later raw session of the round holds as
    # held out: cleared and recorded as a protected trial is, never beneath the withheld root.
    bin_dir = moved / "session" / "bin"
    assert sorted(p.name for p in bin_dir.iterdir()) == ["python3"]
    links = [e for e in _cleared(moved.parent) if e["kind"] == "link"]
    assert sorted(e["path"] for e in links) == [f"{PLACE}/session/bin/{p}" for p in PROGRAMS]
    assert not list(_baseline(rig).glob(f"*/*/{PLACE}"))


def _planted(rig: Rig) -> Path:
    """A link beneath the withheld root, as a store a protected trial left with its links is."""
    planted = withheld_root(rig.made.store, "control") / "planted"
    planted.mkdir(parents=True, exist_ok=True)
    (planted / "x").symlink_to(rig.root)
    return planted


def _assembled(rig: Rig) -> list[dict[str, Any]]:
    record = json.loads((rig.root / "out" / ROUND_RECORD).read_bytes())
    from physgate.evaluation.harness_round import HARNESS_ROUNDS

    place = withheld_root(rig.made.store, "control") / HARNESS_ROUNDS / str(record["round"])
    lines = [json.loads(x) for x in (place / "ledger.jsonl").read_text().splitlines()]
    return [x for x in lines if x["kind"] == "assembled"]


def _visible_place(rig: Rig, only: int) -> tuple[str, dict[str, Any]]:
    return run_round(
        rig.inputs(trials=2, seed_base=1, order_seed=1124),
        driver=rig.driver(),
        scorer=_score,
        sleep=lambda _: None,
        only=only,
        resume=only > 0,
    )


def test_a_harness_trial_halted_on_an_incident_gives_no_figure_and_its_pair_a_cell_s_cap(
    rig: Rig,
) -> None:
    planted = _planted(rig)
    _visible_place(rig, 0)
    (planted / "x").unlink()
    planted.rmdir()
    status, summary = _visible_place(rig, 1)
    assert status == "done", summary
    first, second = _assembled(rig)
    assert _incidents(rig) == ["withheld_file_unsure"]
    assert first["harness_total"] is None
    assert first["no_figure"]["because"] == "incident", first["no_figure"]
    assert second["harness_total"] is not None and second["no_figure"] is None
    with pytest.raises(PerRoleError, match="incident"):
        harness_total(Path(first["run_dir"]))
    assert summary.get("no_figure") == {"visible": 1}
    # The raw pairs: the clean trial's capped at its own total, the halted one's by the cell's
    # rule, at the same task's other figure.
    raw = _raw(rig, _cell_runs(rig), StandInArm())
    assert not isinstance(raw, BaselineError), raw.context
    caps = {
        json.loads(c.read_bytes())["rule"]: json.loads(c.read_bytes())["cap"]
        for c in (rig.root / "raw").glob("work/*/harness/cap.json")
    }
    assert caps == {"pair": second["harness_total"], "task_largest": second["harness_total"]}


def _cell_runs(rig: Rig) -> RunSet:
    runs = RunSet.model_validate_json(next((rig.root / "out").glob("**/*runs.json")).read_bytes())
    for entry in runs.trials:
        _installed(Path(entry.run_dir))
    return runs


def test_a_cell_whose_every_trial_halted_on_an_incident_gives_no_cap(rig: Rig) -> None:
    _planted(rig)
    _visible_place(rig, 0)
    status, summary = _visible_place(rig, 1)
    assert _incidents(rig) == ["withheld_file_unsure", "withheld_file_unsure"]
    assert [x["no_figure"]["because"] for x in _assembled(rig)] == ["incident", "incident"]
    assert status == "done_without_caps", summary
    assert summary.get("no_figure") == {"visible": 2}
    # The baseline has nothing to cap either raw trial at: it refuses before any session.
    arm = StandInArm()
    raw = _raw(rig, _cell_runs(rig), arm)
    assert isinstance(raw, BaselineError), "a raw trial ran with no cap the rule could give"
    assert raw.context["refused_because"] == "no_cap_in_the_cell", raw.context
    assert arm.calls == []


def test_a_round_killed_inside_the_check_after_the_move_makes_it_on_its_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)
    planted = withheld_root(rig.made.store, "control") / "planted"

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        planted.mkdir()
        (planted / "x").symlink_to(work)

    checks = runner._withheld_clean

    def killed(_trial: Any, _held: Any) -> None:  # noqa: ANN401
        raise Killed

    monkeypatch.setattr(runner, "_withheld_clean", killed)
    with pytest.raises(Killed):
        _raw(rig, runs, StandInArm(left=leave))
    # Killed once the trial was withheld, before the check passed: its record of work is there.
    assert _trial(rig).is_dir()
    monkeypatch.setattr(runner, "_withheld_clean", checks)
    raw = _raw(rig, runs, StandInArm(), resume=True)
    assert isinstance(raw, BaselineError), "the resume went on with the check never made"
    assert raw.context["refused_because"] == "withheld_file_unsure", raw.context
    assert [x["because"] for x in _ledger(rig) if x["kind"] == "stopped"] == [
        "withheld_file_unsure"
    ]
    after = _next_place(rig)
    assert isinstance(after, RoundError) and after.context["refused_because"] == "work_left"


def test_a_clearing_a_kill_cut_short_is_finished_and_its_record_added_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trial = tmp_path / "trial"
    (trial / PLACE / "session" / "bin").mkdir(parents=True)
    (trial / "harness").mkdir()
    for name in PROGRAMS:
        (trial / PLACE / "session" / "bin" / name).symlink_to(tmp_path / name)
    record = trial / "harness" / CLEARED
    acted = secured._act
    done: list[str] = []

    def cut(top: int, entry: Any) -> None:  # noqa: ANN401
        if done:
            raise Killed
        acted(top, entry)
        done.append(entry.path)

    monkeypatch.setattr(secured, "_act", cut)
    with pytest.raises(Killed):
        secured.clear_for_withholding(trial, record)
    # Written whole before the first change: every entry the pass found, one of them gone.
    assert record.is_file(), "the first change was made before anything was recorded"
    assert [e["path"] for e in _cleared(trial)] == [f"{PLACE}/session/bin/{p}" for p in PROGRAMS]
    assert len(list((trial / PLACE / "session" / "bin").iterdir())) == len(PROGRAMS) - 1
    monkeypatch.setattr(secured, "_act", acted)
    assert secured.clear_for_withholding(trial, record) == len(PROGRAMS) - 1
    assert [e["path"] for e in _cleared(trial)] == [f"{PLACE}/session/bin/{p}" for p in PROGRAMS]
    assert list((trial / PLACE / "session" / "bin").iterdir()) == []
    assert withheld.survey_found([str(trial)])[1] == []
    # Nothing left to clear: nothing written.
    before = record.read_bytes()
    assert secured.clear_for_withholding(trial, record) == 0
    assert record.read_bytes() == before


def test_a_place_the_clearing_cannot_walk_whole_stops_the_round_before_it_is_moved(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _first_place(rig)

    def too_many(_top: int) -> list[Any]:
        raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))

    monkeypatch.setattr(secured, "_found", too_many)
    raw = _raw(rig, runs, StandInArm())
    assert isinstance(raw, BaselineError), "a place the clearing could not walk was withheld"
    assert raw.context["refused_because"] == "place_not_cleared", raw.context
    assert [x["because"] for x in _ledger(rig) if x["kind"] == "stopped"] == ["place_not_cleared"]
    # Left where it ran, in the work root, with its record of work: never withheld so.
    assert not list(_baseline(rig).glob(f"*/*/{PLACE}"))
    assert list(rig.made.store.glob(f"control/work/*/{PLACE}/session/bin"))


def _closed_tree(tmp_path: Path) -> tuple[Path, Path]:
    trial = tmp_path / "trial"
    closed = trial / PLACE / "worktree" / "closed"
    closed.mkdir(parents=True)
    (trial / "harness").mkdir()
    closed.chmod(0o000)
    return trial, closed


@pytest.mark.parametrize("swapped_for", ["a link to a directory elsewhere", "another directory"])
def test_a_closed_directory_swapped_before_it_is_opened_is_never_changed_through_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, swapped_for: str
) -> None:
    trial, closed = _closed_tree(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o500)
    elsewhere.chmod(0o500)
    walked = secured._found
    swapped: list[bool] = []

    def then_swapped(top: int) -> list[Any]:
        found = walked(top)
        if swapped:
            return found  # swapped once, after the first walk; later walks find what is there
        swapped.append(True)
        # Between the walk and the change, as a process left running could. Moved aside, never
        # removed, so its inode is not taken again by what is put in its place.
        closed.rename(closed.with_name("aside"))
        if swapped_for == "another directory":
            closed.mkdir(mode=0o500)
            closed.chmod(0o500)
        else:
            closed.symlink_to(elsewhere)
        return found

    monkeypatch.setattr(secured, "_found", then_swapped)
    with pytest.raises(secured.PlaceNotCleared):
        secured.clear_for_withholding(trial, trial / "harness" / CLEARED)
    assert stat.S_IMODE(os.stat(elsewhere).st_mode) == 0o500
    if swapped_for == "another directory":
        assert stat.S_IMODE(os.lstat(closed).st_mode) == 0o500
    elsewhere.chmod(0o700)
    closed.with_name("aside").chmod(0o700)
    if not closed.is_symlink():
        closed.chmod(0o700)


@pytest.mark.parametrize("mode", [0o000, 0o300, 0o500, 0o600])
def test_a_directory_closed_to_its_owner_is_opened_through_itself(
    tmp_path: Path, mode: int
) -> None:
    trial, closed = _closed_tree(tmp_path)
    (closed.parent / "inside").mkdir()
    closed.chmod(0o700)
    (closed / "link").symlink_to(tmp_path)
    closed.chmod(mode)
    assert secured.clear_for_withholding(trial, trial / "harness" / CLEARED) == 2
    assert stat.S_IMODE(os.lstat(closed).st_mode) == mode | 0o700
    assert [e["kind"] for e in _cleared(trial)] == ["directory_closed", "link"]
    assert withheld.survey_found([str(trial)])[1] == []


def test_a_sparse_file_with_another_name_is_removed_never_copied(tmp_path: Path) -> None:
    trial = tmp_path / "trial"
    here = trial / PLACE / "worktree"
    here.mkdir(parents=True)
    (trial / "harness").mkdir()
    with (here / "big").open("wb") as made:
        made.truncate(1 << 40)  # a terabyte that holds nothing
    os.link(here / "big", here / "same")
    assert secured.clear_for_withholding(trial, trial / "harness" / CLEARED) == 2
    assert sorted(here.iterdir()) == []
    assert [(e["path"], e["names"]) for e in _cleared(trial)] == [
        (f"{PLACE}/worktree/big", 2),
        (f"{PLACE}/worktree/same", 2),
    ]
    assert withheld.survey_found([str(trial)])[1] == []
