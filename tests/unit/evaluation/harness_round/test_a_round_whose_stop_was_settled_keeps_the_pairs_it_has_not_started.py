"""A round whose stop was settled keeps the pairs it has not started.

A baseline round that stops on an entry for a cause never reaches its later entries, so another
round may take their pairs: they read as free. A stop of a trial's move is different once the
round's own resume has settled it (its ``stop_cleared`` line): the round goes on to its later
entries. From that line on the stop is read by no other round, so the later pairs stay the
round's own, also when the round was killed before the next entry's session started; and an
entry whose session was no trial stands, once settled, where its own line leaves it. A stop for
a cause no resume settles, standing or written after the settled one, is read as before. A stop
of a trial's move that still stands gives up nothing either: the round can be resumed and go on,
so its later pairs stay its own whether or not the trial's record of work is still there.

The line that settles is written before the trial's record of work is removed. So a kill between
the two never leaves a stop standing with no record of work, which would let another round start
and take the later pairs as given up: either the record is still there and refuses every other
start, or the stop is settled.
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
from baseline_fixtures import steps
from round_rig import PRICES, SCORED, Rig, StandInArm, make_rig, setup_for
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _client_tree,
)
from test_the_two_arms_wait_for_the_usage_limit_alike_and_count_a_pair_once import _installed

from physgate.evaluation.baseline import runner, secured
from physgate.evaluation.baseline.pairs import standing_in
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits, RunSet, run_baseline
from physgate.evaluation.harness_round import run_round
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.tiers.store import WORKING, role_root, withheld_root

UNSURE = "withheld_file_unsure"
#: The stand-in usage limit's reset, an instant before it and one after.
RESET = 1794572400
BEFORE = datetime(2026, 11, 13, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 1, tzinfo=UTC)


def _score(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
    return dict(SCORED)


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _runs(path: Path) -> RunSet:
    runs = RunSet.model_validate_json(path.read_bytes())
    for entry in runs.trials:
        _installed(Path(entry.run_dir))
    return runs


def _sets(rig: Rig) -> tuple[RunSet, RunSet, RunSet]:
    """A harness round of two places: its whole set, and each place's one-entry set."""
    status, summary = run_round(
        rig.inputs(), driver=rig.driver(), scorer=_score, sleep=lambda _: None
    )
    assert status == "done", summary
    out = rig.root / "out"
    whole = _runs(out / "visible.runs.json")
    assert len(whole.trials) == 2
    return whole, _runs(out / "trials" / "0000.runs.json"), _runs(out / "trials" / "0001.runs.json")


def _raw(rig: Rig, runs: RunSet, out: Path, arm: StandInArm | None = None, **how: Any) -> Any:  # noqa: ANN401
    try:
        return run_baseline(
            store=rig.made.store,
            role="control",
            version=rig.made.version,
            runs=runs,
            out=out,
            setup_for=setup_for,
            score=_score,
            prices=load_price_sheet(PRICES),
            arm=arm or StandInArm(),
            sleep=lambda _s: None,
            **how,
        )
    except (BaselineError, RoundWaits) as exc:
        return exc


def _because(outcome: Any) -> str | None:  # noqa: ANN401
    return outcome.context.get("refused_because") if isinstance(outcome, BaselineError) else None


def _id(out: Path) -> str:
    return str(json.loads((out / "ledger.jsonl").read_text().splitlines()[0])["round"])


def _kinds(out: Path) -> list[str]:
    """The round's ledger lines of its entries, each as ``<entry>:<kind>``, a stop with its name."""
    lines = steps(json.loads(x) for x in (out / "ledger.jsonl").read_text().splitlines())
    return [
        f"{x['index']}:{x['kind']}" + (f":{x['because']}" if x["kind"] == "stopped" else "")
        for x in lines
        if "index" in x
    ]


def _planted(rig: Rig) -> Path:
    return withheld_root(rig.made.store, "control") / "planted"


def _plants(rig: Rig) -> Any:  # noqa: ANN401 - what a session leaves
    """A link beside the trial beneath the withheld root, where no clearing of it reaches."""

    def leave(work: Path, _harness: Path) -> None:
        _client_tree(work)
        _planted(rig).mkdir()
        (_planted(rig) / "x").symlink_to(work)

    return leave


def _killed_before_the_next_entry(monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: ANN401
    """The round's process killed as it reaches its second entry, before any line of it."""
    checking = runner._require_before_started

    def killed(trial: Any, *given: Any) -> None:  # noqa: ANN401
        if trial.index == 1:
            raise Killed
        checking(trial, *given)

    monkeypatch.setattr(runner, "_require_before_started", killed)
    return checking


def test_a_round_settled_and_killed_before_its_next_entry_keeps_that_entry_s_pair(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole, _, later = _sets(rig)
    first = rig.root / "raws" / "first"
    arm = StandInArm(left=_plants(rig))
    raw = _raw(rig, whole, first, arm)
    assert _because(raw) == UNSURE, raw
    assert _kinds(first) == ["0:started", "0:moving", f"0:stopped:{UNSURE}"]
    # A person removes the cause; the resume settles the stop, records the trial, and the
    # round's process is killed before its second entry has a line.
    shutil.rmtree(_planted(rig))
    arm.left = None
    checking = _killed_before_the_next_entry(monkeypatch)
    with pytest.raises(Killed):
        _raw(rig, whole, first, arm, resume=True)
    monkeypatch.setattr(runner, "_require_before_started", checking)
    assert _kinds(first)[2:] == [f"0:stopped:{UNSURE}", "0:stop_cleared", "0:recorded"]
    # Another round asks for the later pair: it is the first round's still.
    other_arm = StandInArm()
    other = _raw(rig, later, rig.root / "raws" / "other", other_arm)
    assert _because(other) == "pair_claimed", "another round took a pair the settled round holds"
    assert other.context["earlier_round"] == _id(first)
    assert other_arm.calls == []
    # The first round's resume goes on and ends, each entry recorded once.
    raw = _raw(rig, whole, first, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert _kinds(first)[4:] == ["0:recorded", "1:started", "1:moving", "1:recorded"]
    assert len(arm.calls) == 2
    # Ended, its pairs read as recorded to every other round.
    assert _because(_raw(rig, later, rig.root / "raws" / "after")) == "pair_recorded"


def test_a_settled_session_that_was_no_trial_holds_its_pair_as_a_session_not_settled(
    rig: Rig,
) -> None:
    whole, zero, later = _sets(rig)
    first = rig.root / "raws" / "first"
    arm = StandInArm(left=_plants(rig), limited={1: RESET})
    raw = _raw(rig, whole, first, arm, now=lambda: BEFORE)
    assert _because(raw) == UNSURE, raw
    shutil.rmtree(_planted(rig))
    arm.left = None
    waits = _raw(rig, whole, first, arm, resume=True, now=lambda: BEFORE)
    assert isinstance(waits, RoundWaits), getattr(waits, "context", waits)
    assert _kinds(first) == ["0:started", "0:limit", f"0:stopped:{UNSURE}", "0:stop_cleared"]
    # The round waits for the reset and is resumed: no other round is told it stopped for a
    # cause, and none takes the entry it has not reached.
    same = _raw(rig, zero, rig.root / "raws" / "same", now=lambda: BEFORE)
    assert _because(same) == "pair_started", getattr(same, "context", same)
    other = _raw(rig, later, rig.root / "raws" / "other", now=lambda: BEFORE)
    assert _because(other) == "pair_claimed", getattr(other, "context", other)
    raw = _raw(rig, whole, first, arm, resume=True, now=lambda: LATER)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    assert _kinds(first)[4:] == ["0:started", "0:moving", "0:recorded"] + [
        "1:started",
        "1:moving",
        "1:recorded",
    ]


def test_a_round_stopped_for_a_cause_that_stands_gives_up_the_pairs_it_has_not_started(
    rig: Rig,
) -> None:
    whole, zero, later = _sets(rig)
    first = rig.root / "raws" / "first"
    stopped = _raw(rig, whole, first, StandInArm(answered={1: "claude-other-1"}))
    assert _because(stopped) == "pair_differs", stopped
    # The pair's stop, and the check after its move kept clean: what a once more is given on.
    assert _kinds(first) == ["0:started", "0:stopped:pair", "0:left_surveyed"]
    same = _raw(rig, zero, rig.root / "raws" / "same")
    assert _because(same) == "pair_stopped", getattr(same, "context", same)
    assert same.context["earlier_round"] == _id(first)
    # The round never reaches its second entry: another round runs that pair.
    other = _raw(rig, later, rig.root / "raws" / "other")
    assert not isinstance(other, BaseException), getattr(other, "context", other)
    assert _kinds(rig.root / "raws" / "other") == ["0:started", "0:moving", "0:recorded"]


def test_a_stop_of_the_move_that_stands_holds_every_other_round_off_the_store(rig: Rig) -> None:
    whole, _, later = _sets(rig)
    first = rig.root / "raws" / "first"
    raw = _raw(rig, whole, first, StandInArm(left=_plants(rig)))
    assert _because(raw) == UNSURE, raw
    shutil.rmtree(_planted(rig))
    # Not yet settled: the trial's record of work refuses every other start.
    other_arm = StandInArm()
    other = _raw(rig, later, rig.root / "raws" / "other", other_arm)
    assert isinstance(other, BaselineError), "another round started beside a trial not settled"
    assert other_arm.calls == []


def _records_of_work(rig: Rig) -> list[str]:
    root = role_root(rig.made.store, "control")
    return sorted(p.name for p in root.iterdir() if p.name.endswith(WORKING))


def _stopped_after_its_move(rig: Rig, whole: RunSet, out: Path, arm: StandInArm) -> str:
    """The round stopped on its first entry once the trial was moved; the cause then removed."""
    arm.left = _plants(rig)
    raw = _raw(rig, whole, out, arm)
    assert _because(raw) == UNSURE, raw
    shutil.rmtree(_planted(rig))
    arm.left = None
    return UNSURE


def _stopped_before_its_move(
    rig: Rig, whole: RunSet, out: Path, arm: StandInArm, monkeypatch: pytest.MonkeyPatch
) -> str:
    """The round stopped on its first entry where the trial ran; the cause then removed."""
    walked = secured._found

    def too_many(_top: int) -> list[Any]:
        raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))

    monkeypatch.setattr(secured, "_found", too_many)
    raw = _raw(rig, whole, out, arm)
    assert _because(raw) == "place_not_cleared", raw
    monkeypatch.setattr(secured, "_found", walked)
    return "place_not_cleared"


@pytest.mark.parametrize("moved", [True, False], ids=["moved", "where it ran"])
@pytest.mark.parametrize("line_written", [False, True], ids=["before the line", "after the line"])
def test_a_kill_inside_the_settle_never_leaves_a_stop_standing_with_no_record_of_work(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, moved: bool, line_written: bool
) -> None:
    whole, _, later = _sets(rig)
    first = rig.root / "raws" / "first"
    arm = StandInArm()
    if moved:
        stop = _stopped_after_its_move(rig, whole, first, arm)
    else:
        stop = _stopped_before_its_move(rig, whole, first, arm, monkeypatch)
    assert len(_records_of_work(rig)) == 1
    # The resume's check reads clean; the process is killed at the line that settles the stop.
    settling = runner._stop_settled

    def killed(*given: Any) -> None:  # noqa: ANN401
        if line_written:
            settling(*given)
        raise Killed

    monkeypatch.setattr(runner, "_stop_settled", killed)
    with pytest.raises(Killed):
        _raw(rig, whole, first, arm, resume=True)
    monkeypatch.setattr(runner, "_stop_settled", settling)
    settled = ["0:stop_cleared"] if line_written else []
    assert _kinds(first) == ["0:started", "0:moving", f"0:stopped:{stop}", *settled]
    # Either way the record of work is still there, and refuses every other start.
    assert len(_records_of_work(rig)) == 1, "the record of work went before the stop was settled"
    other_arm = StandInArm()
    try:
        other = _raw(rig, later, rig.root / "raws" / "other", other_arm)
    except Exception as exc:  # noqa: BLE001 - whichever refusal the store's leftovers give
        other = exc
    assert isinstance(other, Exception), "another round started beside a settle a kill cut"
    assert other.context["refused_because"] == "work_left", other.context  # type: ignore[attr-defined]
    assert other_arm.calls == []
    # The first round's resume goes on from it and ends: each entry recorded once.
    raw = _raw(rig, whole, first, arm, resume=True)
    assert not isinstance(raw, BaseException), getattr(raw, "context", raw)
    kinds = _kinds(first)
    assert kinds.count("0:stop_cleared") == 1 and kinds.count("0:recorded") == 1, kinds
    assert kinds[-3:] == ["1:started", "1:moving", "1:recorded"], kinds
    assert len(arm.calls) == 2 and _records_of_work(rig) == []
    assert _because(_raw(rig, later, rig.root / "raws" / "after")) == "pair_recorded"


def _line(kind: str, index: int, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"kind": kind, "index": index, **more}


ROUND = {"kind": "round", "round": "r"}
SCORED_THEN_STOPPED = [
    ROUND,
    _line("started", 0),
    _line("moving", 0),
    _line("stopped", 0, because=UNSURE),
]
LIMITED_THEN_STOPPED = [
    ROUND,
    _line("started", 0),
    _line("limit", 0),
    _line("stopped", 0, because=UNSURE),
]


@pytest.mark.parametrize(
    ("lines", "entry", "stands"),
    [
        # A stop of the move that stands: the entry is stopped; the round can be resumed, so
        # the entries it has not started stay its own.
        (SCORED_THEN_STOPPED, 0, "stopped"),
        (SCORED_THEN_STOPPED, 1, "claimed"),
        # Settled, not yet recorded: the entry's session is not settled, the round goes on.
        ([*SCORED_THEN_STOPPED, _line("stop_cleared", 0)], 0, "started"),
        ([*SCORED_THEN_STOPPED, _line("stop_cleared", 0)], 1, "claimed"),
        # Settled and recorded.
        ([*SCORED_THEN_STOPPED, _line("stop_cleared", 0), _line("recorded", 0)], 0, "recorded"),
        ([*SCORED_THEN_STOPPED, _line("stop_cleared", 0), _line("recorded", 0)], 1, "claimed"),
        # A session that was no trial, settled: it stands as a session not settled.
        ([*LIMITED_THEN_STOPPED, _line("stop_cleared", 0)], 0, "started"),
        ([*LIMITED_THEN_STOPPED, _line("stop_cleared", 0)], 1, "claimed"),
        # A stop written after the settled one stands.
        (
            [
                *LIMITED_THEN_STOPPED,
                _line("stop_cleared", 0),
                _line("started", 0),
                _line("stopped", 0, because="pair"),
            ],
            0,
            "stopped",
        ),
        (
            [
                *LIMITED_THEN_STOPPED,
                _line("stop_cleared", 0),
                _line("started", 0),
                _line("stopped", 0, because="pair"),
            ],
            1,
            "free",
        ),
        # The settled entry recorded, the next one stopped: the third is free.
        (
            [
                *SCORED_THEN_STOPPED,
                _line("stop_cleared", 0),
                _line("recorded", 0),
                _line("started", 1),
                _line("stopped", 1, because="pair"),
            ],
            2,
            "free",
        ),
        # A settled stop of one entry settles no other entry's.
        ([*SCORED_THEN_STOPPED, _line("stop_cleared", 1)], 0, "stopped"),
        ([*SCORED_THEN_STOPPED, _line("stop_cleared", 1)], 2, "claimed"),
        # A line that settles comes after the stop it settles, never before it.
        ([ROUND, _line("stop_cleared", 0), *SCORED_THEN_STOPPED[1:]], 0, "stopped"),
        ([ROUND, _line("stop_cleared", 0), *SCORED_THEN_STOPPED[1:]], 1, "claimed"),
    ],
)
def test_where_an_entry_stands_is_read_past_a_settled_stop_and_no_other(
    lines: list[dict[str, Any]], entry: int, stands: str
) -> None:
    assert standing_in(lines, entry) == stands
