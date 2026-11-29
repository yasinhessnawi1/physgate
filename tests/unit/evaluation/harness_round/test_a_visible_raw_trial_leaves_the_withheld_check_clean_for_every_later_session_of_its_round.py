"""A visible raw trial leaves the withheld-file tripwire clean for every later session of its round.

A visible trial's whole directory is moved beneath the round's own directory once it is recorded,
and that directory is held out from every later raw session of the same round, whatever its
tier: its sentinel's tripwire surveys it at its start, and takes anything there that is not a
directory it can list or a regular file with one name as a file it cannot be sure of. A real raw
session's place holds such entries by construction (its ``bin`` holds a link to each program of
the recorded tool environment), and a session can make more itself. So the runner clears every
trial's directory before it moves it, visible or protected, recording what it changed in the
harness's directory of the trial; and once it is moved, surveys what every later session of the
store and of the round holds as held out, stopping the round under its own name, its record of
work kept, where that is not clean.

Every later session of the round is hit, not only another entry's: an entry's second session
(the machine's one more go, a resume after a kill) holds the round's directory too, where its
first session's place lies.

On the rig: the harness round's real driver and loop make the cell; the raw trials the baseline's
own runner with the stand-in arm, whose session's place is wired to a recorded tool environment
by the real wiring, and whose start is surveyed as its sentinel's first check surveys it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from round_rig import Rig, StandInArm, make_rig
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _raw,
    _score,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    WiredThenKilled,
    _incidents,
    _ledger,
    _unsure,
)
from test_the_two_arms_wait_for_the_usage_limit_alike_and_count_a_pair_once import _installed

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.runner import BaselineError, RunSet
from physgate.evaluation.baseline.secured import CLEARED
from physgate.evaluation.harness_round import run_round
from physgate.evaluation.tiers.store import PLACE, leftover_refusal

#: The programs the stand-in arm's recorded environment gives every session by name.
PROGRAMS = ("avrsim", "pio", "platformio")
#: A result the session ended on that is the machine's: the entry is given one more go.
API_ERROR = {"is_error": True, "terminal_reason": "api_error", "api_error_status": 529}
#: What the tripwire says of a link: it is no regular file.
NOT_A_FILE = "not a regular file"


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _visible_cell(rig: Rig, trials: int) -> RunSet:
    """The visible cell's harness round, every trial of one task, and the tier's run set."""
    status, summary = run_round(
        rig.inputs(tiers=("visible",), trials=trials, tasks=1, seed_base=1, order_seed=1124),
        driver=rig.driver(),
        scorer=_score,
        sleep=lambda _: None,
    )
    assert status == "done", summary
    (made,) = (rig.root / "out").glob("**/visible.runs.json")
    runs = RunSet.model_validate_json(made.read_bytes())
    assert len(runs.trials) == trials
    for entry in runs.trials:
        _installed(Path(entry.run_dir))
    return runs


def _said(surveyed: list[list[tuple[str, str]]]) -> list[list[str]]:
    """Each start's survey by what was found, no path: what a row asserts on."""
    return [[what for _, what in found] for found in surveyed]


def _moved(rig: Rig, name: str) -> Path:
    """A finished visible trial's directory beneath the round's own directory."""
    trial = rig.root / "raw" / "work" / name
    assert trial.is_dir(), sorted(p.name for p in (rig.root / "raw" / "work").iterdir())
    return trial


def _cleared(trial: Path) -> list[dict[str, Any]]:
    """What was cleared, as recorded in the harness's directory of the trial."""
    record = trial / "harness" / CLEARED
    assert record.is_file(), "nothing recorded in the harness's directory of what was cleared"
    entries: list[dict[str, Any]] = json.loads(record.read_bytes())["cleared"]
    return entries


def _program_links_cleared(trial: Path) -> None:
    """The trial's ``bin`` as the wiring made it, its program links gone and each recorded."""
    assert sorted(p.name for p in (trial / PLACE / "session" / "bin").iterdir()) == ["python3"]
    bin_dir = f"{PLACE}/session/bin/"
    links = [e for e in _cleared(trial) if e["kind"] == "link" and e["path"].startswith(bin_dir)]
    assert sorted(e["path"] for e in links) == [f"{bin_dir}{p}" for p in PROGRAMS]
    assert all(e["target"].endswith(f"/bin/{Path(e['path']).name}") for e in links)


@pytest.mark.parametrize("entries", [2, 3])
def test_every_visible_entry_of_a_round_starts_on_a_clean_survey(rig: Rig, entries: int) -> None:
    runs = _visible_cell(rig, entries)
    arm = StandInArm()
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, BaselineError), raw.context
    # Before: each later start found every earlier session's three program links
    # (``[[], [3 links]]``, ``[[], [3 links], [6 links]]``): every call of it refused.
    assert _said(arm.surveyed) == [[]] * entries
    for index in range(entries):
        _program_links_cleared(_moved(rig, f"{index:04d}-1"))
    assert _unsure(rig) == []
    assert [x for x in _ledger(rig) if x["kind"] == "stopped"] == []


def test_what_a_visible_session_made_itself_is_cleared_and_recorded(rig: Rig) -> None:
    runs = _visible_cell(rig, 2)
    outside = rig.root / "outside.txt"
    outside.write_text("a file of the user's elsewhere\n")

    def leave(work: Path, _harness: Path) -> None:
        if (work.parent.name.rsplit("-", 2)[-2]) != "0000":
            return  # the second entry's session leaves only what its wiring made
        deep = work / "worktree" / "a" / "b"
        deep.mkdir(parents=True)
        (deep / "root").symlink_to("/")
        os.mkfifo(deep / "pipe")
        (deep / "one.txt").write_text("one\n")
        os.link(deep / "one.txt", deep / "two.txt")
        os.link(outside, deep / "outside.txt")
        closed = work / "worktree" / "closed"
        closed.mkdir()
        (closed / "up").symlink_to("..")
        closed.chmod(0o500)

    arm = StandInArm(left=leave)
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, BaselineError), raw.context
    assert _said(arm.surveyed) == [[], []]
    trial = _moved(rig, "0000-1")
    found = {(e["path"], e["kind"]) for e in _cleared(trial)}
    deep = f"{PLACE}/worktree/a/b"
    expected = {
        (f"{deep}/root", "link"),
        (f"{deep}/pipe", "fifo"),
        (f"{deep}/one.txt", "other_names"),
        (f"{deep}/two.txt", "other_names"),
        (f"{deep}/outside.txt", "other_names"),
        (f"{PLACE}/worktree/closed", "directory_closed"),
        (f"{PLACE}/worktree/closed/up", "link"),
    }
    assert expected <= found, sorted(expected - found)
    assert {e["target"] for e in _cleared(trial) if e["path"] == f"{deep}/root"} == {"/"}
    # Never followed, never copied: the user's file elsewhere has its one name again.
    assert os.stat(outside).st_nlink == 1
    assert outside.read_text() == "a file of the user's elsewhere\n"
    assert not any(
        os.path.lexists(trial / deep / n) for n in ("root", "pipe", "one.txt", "two.txt")
    )
    _program_links_cleared(trial)


def test_an_entry_s_second_session_starts_on_a_clean_survey_of_its_first_session_s_place(
    rig: Rig,
) -> None:
    # One entry, as the interleaved runbook runs a round: its first session ended on the
    # machine, so the entry is given one more go, in a place of its own beside the first's.
    runs = _visible_cell(rig, 1)
    arm = StandInArm(ended={1: API_ERROR})
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, BaselineError), raw.context
    assert len(arm.calls) == 2
    # Before: ``[[], [3 links]]``, the first session's program links beneath the round.
    assert _said(arm.surveyed) == [[], []]
    _program_links_cleared(_moved(rig, "0000-1"))
    _program_links_cleared(_moved(rig, "0000-2"))


def test_a_killed_visible_session_s_place_is_cleared_when_its_resume_moves_it(rig: Rig) -> None:
    runs = _visible_cell(rig, 2)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    (left,) = rig.made.store.glob(f"**/{PLACE}/session/bin")
    assert {p.name for p in left.iterdir() if p.is_symlink()} == set(PROGRAMS)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    # The killed session's place was moved beneath the round on the resume; the entry's next
    # session, and the next entry's, start on a clean survey. Before: 3 links, then 6.
    assert _said(arm.surveyed) == [[], []]
    killed = _moved(rig, "0000-1")
    assert {e["kind"] for e in _cleared(killed)} == {"link"}
    assert _incidents(rig) == []


def _plant_beside(rig: Rig) -> Path:
    """A link beneath the round's own directory, beside its trials, where no clearing reaches."""
    planted = rig.root / "raw" / "planted"
    planted.mkdir()
    (planted / "x").symlink_to(rig.root)
    return planted


def test_a_round_s_directory_left_unclean_beside_a_visible_trial_stops_the_round(
    rig: Rig,
) -> None:
    runs = _visible_cell(rig, 2)

    def leave(work: Path, _harness: Path) -> None:
        # As a stray process might leave one, while the first session runs.
        if not (rig.root / "raw" / "planted").exists():
            _plant_beside(rig)

    arm = StandInArm(left=leave)
    raw = _raw(rig, runs, arm)
    assert isinstance(raw, BaselineError), "the round went on over a directory that halts its next"
    assert raw.context["refused_because"] == "withheld_file_unsure", raw.context
    assert raw.context["found"] == "1"
    assert str(rig.root) not in str(raw) and "planted" not in str(raw)
    assert [x["because"] for x in _ledger(rig) if x["kind"] == "stopped"] == [
        "withheld_file_unsure"
    ]
    # Stopped once the first trial was moved, before the second entry's session started; its
    # record of work kept, so nothing starts on the store until a person has looked.
    assert len(arm.calls) == 1
    _moved(rig, "0000-1")
    refused = leftover_refusal(rig.made.store)
    assert refused is not None and refused[0] == "work_left", refused


def test_a_round_killed_inside_the_check_after_a_visible_move_makes_it_on_its_resume(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _visible_cell(rig, 1)

    def leave(work: Path, _harness: Path) -> None:
        if not (rig.root / "raw" / "planted").exists():
            _plant_beside(rig)

    checks = runner._withheld_clean
    made: list[bool] = []

    def killed(_trial: Any, _held: Any) -> None:  # noqa: ANN401
        made.append(True)
        raise Killed

    monkeypatch.setattr(runner, "_withheld_clean", killed)
    with pytest.raises(Killed):
        _raw(rig, runs, StandInArm(left=leave))
    assert made, "no check was made once the visible trial was moved"
    _moved(rig, "0000-1")
    monkeypatch.setattr(runner, "_withheld_clean", checks)
    raw = _raw(rig, runs, StandInArm(), resume=True)
    assert isinstance(raw, BaselineError), "the resume went on with the check never made"
    assert raw.context["refused_because"] == "withheld_file_unsure", raw.context
    assert [x["because"] for x in _ledger(rig) if x["kind"] == "stopped"] == [
        "withheld_file_unsure"
    ]
