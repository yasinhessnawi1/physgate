"""A held-out canary in any raw session's stream stops the round, and the round marks the version.

A canary is held-out material in a session's stream, whatever tier the trial itself is on: a
session on a visible task that shows a protected task's canary of the same version has seen
held-out material as surely as one on a held-out task. These rows hold one rule over the four
cases, a session that finished or one a kill left, on a protected trial or a visible one:

- **the round stops** ``held_out_seen``, before anything else is read of the session: no score,
  no line, no session after it, no resume that settles it, no once-more as a new round. Its
  record of work is kept however its move read, so nothing starts on the store until a person
  has looked;
- **the round itself writes the register's line**, by the register's own scan of the trial's
  record where it lies, once the stop is named. A finished visible trial lies in the round's own
  directory, which no scan reads; a killed session left no record at all, so the round writes
  what the register reads of one (that a canary showed, and the run's held-out digests, which
  name the version) beside the trial's other harness files;
- **a mark that fails in any way leaves the stop standing** and is named beside it
  (``version_not_marked``); each later start of the round makes it again, so a kill between the
  stop and the mark is made good;
- **a killed session's stop is on the ledger before its ``killed`` line**, and before its streams
  are removed where the credential in hand is another: no kill of the resume leaves an entry
  that reads as one to run again.

A session that showed no canary, finished or killed, is read as before; so is a record that says
no canary was looked for. Rows beside each say so.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
from round_rig import PRICES, Rig, StandInArm, make_rig, setup_for
from test_a_file_in_a_raw_trial_s_place_with_a_name_outside_it_is_never_removed_and_stops_the_round import (  # noqa: E501
    _left,
    _removed_by_a_person,
    _stops,
)
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    Killed,
    _baseline,
    _first_place,
    _score,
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
    REFUSED,
    _hook_log,
    _records_of_work,
    _trial_lines,
    _why,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits, RunSet, run_baseline
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms.raw import RawArmError, RawSetup
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE
from physgate.evaluation.tiers.task import Role, Task
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.run_config import RunConfig, load_run_config

SEEN = "held_out_seen"
NOT_MARKED = "version_not_marked"
PLACES = ["protected", "visible"]
#: What a record of the stand-in arm is told to say of a canary instead of what its stream gave.
NO_FIELD = "no such field"


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _raw(rig: Rig, runs: RunSet, arm: Any, **how: Any) -> Any:  # noqa: ANN401
    """The raw round's record, or what it stopped or waited with."""
    try:
        return run_baseline(
            store=rig.made.store,
            role="control",
            version=rig.made.version,
            runs=runs,
            out=how.pop("out", rig.root / "raw"),
            setup_for=how.pop("setup_for", setup_for),
            score=how.pop("score", _score),
            prices=load_price_sheet(PRICES),
            arm=arm,
            sleep=lambda _s: None,
            **how,
        )
    except (BaselineError, RoundWaits) as exc:
        return exc


def _dies(rig: Rig, runs: RunSet, arm: Any, **how: Any) -> bool:  # noqa: ANN401
    """Whether the round's process was killed at the point the row kills it."""
    try:
        _raw(rig, runs, arm, **how)
    except Killed:
        return True
    return False


def _canary(rig: Rig) -> str:
    """A protected task's canary of the version: held-out material, whatever trial shows it."""
    return sorted(rig.made.canaries)[0]


def _runs_at(rig: Rig, place: str) -> RunSet:
    if place == "protected":
        return _first_place(rig)
    _visible_place(rig, 0)
    return _cell_runs(rig)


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


def _everything_removed_by_a_person(rig: Rig) -> None:
    """The trial wherever it lies, and its record of work: more than the words ask for."""
    for kept in _kept_trials(rig):
        shutil.rmtree(kept)
    _removed_by_a_person(rig)


@dataclass
class Shows(StandInArm):
    """A session that ended, a protected task's canary in its stream as a tool's output.

    ``shows``: per call (from 1), the canary. The record is the stand-in's own, so what it says
    of the canary is what the real scan of the stream said. ``says``: per call, what the record
    says instead (:data:`NO_FIELD`: it holds no such field).
    """

    shows: dict[int, str] = field(default_factory=dict)
    says: dict[int, Any] = field(default_factory=dict)

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        n = len(self.calls) + 1
        if n in self.shows:
            said = {"type": "user", "message": {"content": f"tool output {self.shows[n]}"}}
            self.notices[n] = [said]
        record = super().__call__(task, setup, work, cap=cap, harness=harness)
        if n in self.says:
            if self.says[n] == NO_FIELD:
                record.pop(SEEN, None)
            else:
                record[SEEN] = self.says[n]
            kept = work if harness is None else harness
            (kept / "raw.json").write_text(json.dumps(record))
        return record


@dataclass
class KilledShowing(WiredThenKilled):
    """Killed while its first session runs, a canary already in the stream it leaves."""

    canary: str = ""

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        first = not self.calls
        try:
            return super().__call__(task, setup, work, cap=cap, harness=harness)
        except Killed:
            if first and self.canary:
                said = {"type": "user", "message": {"content": f"tool output {self.canary}"}}
                with (work / "session" / "stdout.jsonl").open("a") as stream:
                    stream.write(json.dumps(said) + "\n")
            raise


def _finished(rig: Rig, place: str) -> tuple[RunSet, Shows, Any]:
    runs = _runs_at(rig, place)
    arm = Shows(shows={1: _canary(rig)})
    return runs, arm, _raw(rig, runs, arm)


def _killed(rig: Rig, place: str) -> tuple[RunSet, KilledShowing]:
    """A round whose runner was killed in its first session, which showed a canary."""
    runs = _runs_at(rig, place)
    arm = KilledShowing(canary=_canary(rig))
    assert _dies(rig, runs, arm)
    return runs, arm


def _stopped(rig: Rig, place: str, how: str) -> tuple[RunSet, StandInArm, Any]:
    """The round as it stops on its first session's canary: finished, or left by a kill."""
    if how == "finished":
        return _finished(rig, place)
    runs, arm = _killed(rig, place)
    return runs, arm, _raw(rig, runs, arm, resume=True)


CASES = [(place, how) for place in PLACES for how in ("finished", "killed")]


# ------------------------------------------------------------------ the stop, in every case


@pytest.mark.parametrize(("place", "how"), CASES)
def test_a_session_that_showed_a_canary_stops_the_round_and_nothing_of_it_is_counted(
    rig: Rig, place: str, how: str
) -> None:
    _runs, arm, raw = _stopped(rig, place, how)
    assert _why(raw) == SEEN, f"the round went on past a session that showed a canary: {raw!r}"
    assert raw.context["session_started"] == "true"
    assert _stops(rig) == [SEEN]
    assert _trial_lines(rig) == [], "a trial that showed held-out material was given a line"
    assert len(arm.calls) == 1, "a session ran after one that showed a canary"
    # Said without a path, a task or the canary itself.
    assert str(rig.root) not in str(raw) and _canary(rig) not in str(raw)


@pytest.mark.parametrize(("place", "how"), CASES)
def test_the_round_itself_writes_the_register_s_line_for_the_version(
    rig: Rig, place: str, how: str
) -> None:
    assert _marks(rig) == []
    _runs, _arm, raw = _stopped(rig, place, how)
    assert isinstance(raw, BaselineError), raw
    # The register's own line, written by the round: no later scan and no kept file is needed.
    assert _marks(rig) == [("raw_record", rig.made.version)], "the round wrote no mark of its own"
    assert raw.context.get("version_marked") == "true", raw.context
    _everything_removed_by_a_person(rig)
    assert rig.made.version in _marked_now(rig), "the version reads unexposed once the trial went"


@pytest.mark.parametrize(("place", "how"), CASES)
def test_the_record_of_work_is_kept_so_nothing_starts_until_a_person_has_looked(
    rig: Rig, place: str, how: str
) -> None:
    _runs, _arm, raw = _stopped(rig, place, how)
    assert isinstance(raw, BaselineError), raw
    assert len(_records_of_work(rig)) == 1, "the store was left free under an exposure's stop"
    assert _left(rig) == [], "the trial was not moved to where the round keeps its trials"
    assert len(_kept_trials(rig)) == 1


@pytest.mark.parametrize(("place", "how"), CASES)
def test_no_resume_and_no_once_more_gives_the_entry_a_second_session(
    rig: Rig, place: str, how: str
) -> None:
    runs, arm, raw = _stopped(rig, place, how)
    assert isinstance(raw, BaselineError), raw
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) in ("entry_stopped", "version_exposed"), again
    assert _stops(rig) == [SEEN], "a resume added a stop, or settled the one that stood"
    _everything_removed_by_a_person(rig)
    other = StandInArm()
    once = _raw(rig, runs, other, out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert isinstance(once, BaselineError), once
    assert other.calls == [] and len(arm.calls) == 1
    assert _trial_lines(rig) == []


@pytest.mark.parametrize("how", ["finished", "killed"])
def test_the_stop_s_words_say_what_was_recorded_and_what_a_person_removes(
    rig: Rig, how: str
) -> None:
    _runs, _arm, raw = _stopped(rig, "visible", how)
    words = " ".join(str(raw).split())
    assert "showed a held-out canary" in words, words
    assert "the round has recorded that in the register" in words, words
    assert "only the trial's record of work is removed" in words, words
    assert "the trial itself is kept where it lies" in words, words


def test_a_finished_session_that_showed_a_canary_is_never_scored(rig: Rig) -> None:
    _runs, _arm, raw = _finished(rig, "visible")
    assert isinstance(raw, BaselineError), raw
    (kept,) = _kept_trials(rig)
    assert not (kept / "harness" / "score.json").exists(), "a score was written before the stop"
    assert ("moving", None) not in _kinds(rig) and ("recorded", None) not in _kinds(rig)


@pytest.mark.parametrize("said", [NO_FIELD, "yes", 1])
def test_a_record_that_cannot_say_no_canary_showed_is_read_as_one_that_showed(
    rig: Rig,
    said: Any,  # noqa: ANN401
) -> None:
    runs = _runs_at(rig, "visible")
    raw = _raw(rig, runs, Shows(says={1: said}))
    assert _why(raw) == SEEN, raw
    assert _stops(rig) == [SEEN]
    assert _marks(rig) == [("raw_record", rig.made.version)]


# ----------------------------------------------------------- the stop first, then the mark


@pytest.mark.parametrize(("place", "how"), CASES)
def test_the_stop_is_named_before_the_mark_is_tried(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str, how: str
) -> None:
    seen_at_the_mark: list[list[str]] = []
    real = exposure.scan_exposures

    def scan(*a: Any, **k: Any) -> Any:  # noqa: ANN401
        seen_at_the_mark.append(_stops(rig))
        return real(*a, **k)

    monkeypatch.setattr(exposure, "scan_exposures", scan)
    _runs, _arm, raw = _stopped(rig, place, how)
    assert _why(raw) == SEEN, raw
    assert seen_at_the_mark == [[SEEN]], "the mark was tried before the stop was named, or never"


@pytest.mark.parametrize("how", ["finished", "killed"])
@pytest.mark.parametrize("failure", [OSError("the disk is full"), RuntimeError("anything else")])
def test_a_mark_that_fails_in_any_way_leaves_the_stop_standing_and_is_named_beside_it(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str, failure: Exception
) -> None:
    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise failure

    monkeypatch.setattr(exposure, "scan_exposures", fails)
    runs, arm, raw = _stopped(rig, "visible", how)
    assert _why(raw) == SEEN, raw
    assert _stops(rig) == [SEEN, NOT_MARKED]
    assert raw.context.get("version_marked") == "false", raw.context
    assert raw.context.get("mark_refused") == type(failure).__name__, raw.context
    assert "did not reach the register" in " ".join(str(raw).split())
    assert len(_records_of_work(rig)) == 1
    # It is named once, however often the round is started again and the mark fails again.
    for _ in range(2):
        again = _raw(rig, runs, arm, resume=True)
        assert _why(again) == "entry_stopped", again
    assert _stops(rig) == [SEEN, NOT_MARKED] and len(arm.calls) == 1


@pytest.mark.parametrize("how", ["finished", "killed"])
def test_a_register_that_refuses_the_mark_does_not_cost_the_stop(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    def refuses(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise exposure.ExposureError("the register refuses", refused_because="register_unreadable")

    monkeypatch.setattr(exposure, "scan_exposures", refuses)
    _runs, arm, raw = _stopped(rig, "protected", how)
    assert _why(raw) == SEEN, raw
    assert _stops(rig) == [SEEN, NOT_MARKED]
    assert raw.context.get("mark_refused") == "register_unreadable", raw.context
    assert len(arm.calls) == 1


@pytest.mark.parametrize("how", ["finished", "killed"])
def test_a_mark_that_failed_is_made_good_by_the_next_start(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the disk is full")

    monkeypatch.setattr(exposure, "scan_exposures", fails)
    runs, arm, raw = _stopped(rig, "visible", how)
    assert _why(raw) == SEEN and _marks(rig) == [], raw
    monkeypatch.undo()
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError) and len(arm.calls) == 1, again
    assert _marks(rig) == [("raw_record", rig.made.version)], "the next start wrote no mark"


@pytest.mark.parametrize(("place", "how"), CASES)
def test_a_kill_between_the_stop_and_its_mark_is_made_good_by_the_next_start(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, place: str, how: str
) -> None:
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("because") == SEEN:
            raise Killed  # the runner dies as soon as the stop's line reached the disk

    monkeypatch.setattr(runner.Ledger, "add", add)
    if how == "finished":
        runs = _runs_at(rig, place)
        arm: StandInArm = Shows(shows={1: _canary(rig)})
        died = _dies(rig, runs, arm)
    else:
        runs, arm = _killed(rig, place)
        died = _dies(rig, runs, arm, resume=True)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    assert died, "no stop was named for the canary, so nothing was there to be killed after"
    # The stop is named first, so the kill left it standing; the trial lies in the work root.
    assert _stops(rig) == [SEEN] and len(_left(rig)) == 1
    assert _marks(rig) == []
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError) and len(arm.calls) == 1, again
    assert _marks(rig) == [("raw_record", rig.made.version)], "the next start wrote no mark"
    # Here only the trial's removal frees the store; the mark does not go with it.
    _removed_by_a_person(rig)
    assert rig.made.version in _marked_now(rig)


def test_a_stopped_entry_whose_trial_is_gone_and_unmarked_is_named_not_marked(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("because") == SEEN:
            raise Killed

    monkeypatch.setattr(runner.Ledger, "add", add)
    runs, arm = _killed(rig, "visible")
    assert _dies(rig, runs, arm, resume=True)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    # A person removes the trial before any start could make the mark.
    _removed_by_a_person(rig)
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert _marks(rig) == []
    assert _stops(rig) == [SEEN, NOT_MARKED], "a mark that can never be made was passed over"


def test_a_stopped_entry_whose_trial_a_person_removed_once_marked_gets_no_second_stop(
    rig: Rig,
) -> None:
    runs, arm, raw = _stopped(rig, "visible", "killed")
    assert _why(raw) == SEEN, raw
    _everything_removed_by_a_person(rig)
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) in ("entry_stopped", "version_exposed"), again
    assert _stops(rig) == [SEEN]


# ------------------------------------------------------------------- a session a kill left


@pytest.mark.parametrize("place", PLACES)
def test_a_killed_session_s_stop_is_on_the_ledger_before_its_killed_line(
    rig: Rig, place: str
) -> None:
    runs, arm = _killed(rig, place)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == SEEN, raw
    assert _kinds(rig) == [("started", None), ("stopped", SEEN), ("killed", None)]
    assert _ledger(rig)[-1]["held_out_seen"] is True


def test_a_kill_between_the_killed_session_s_lines_does_not_lose_the_stop(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed(rig, "visible")
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("kind") == "killed":
            raise Killed  # the resume dies as soon as the killed line reached the disk

    monkeypatch.setattr(runner.Ledger, "add", add)
    assert _dies(rig, runs, arm, resume=True)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), "a session that showed a canary was run again"
    assert len(arm.calls) == 1 and SEEN in _stops(rig)
    assert _marks(rig) == [("raw_record", rig.made.version)]


def _another_credential(config: RunConfig, role: Role) -> RawSetup:
    return replace(setup_for(config, role), credential=Credential("subscription", "new-one"))


def test_a_killed_session_whose_streams_are_removed_still_stops_and_marks(rig: Rig) -> None:
    runs, arm = _killed(rig, "visible")
    raw = _raw(rig, runs, arm, resume=True, setup_for=_another_credential)
    assert _why(raw) == SEEN, raw
    (kept,) = _kept_trials(rig)
    assert not (kept / PLACE / "session" / "stdout.jsonl").exists()
    assert _marks(rig) == [("raw_record", rig.made.version)]


def test_a_kill_once_a_killed_session_s_streams_are_removed_does_not_lose_the_canary(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm = _killed(rig, "visible")
    real_unlink = runner.os.unlink

    def unlink(path: Any, *a: Any, **k: Any) -> None:  # noqa: ANN401
        real_unlink(path, *a, **k)
        if str(path).endswith("stderr.txt") or str(path).endswith("stdout.jsonl"):
            raise Killed  # the resume dies once the stream that showed the canary is gone

    monkeypatch.setattr(runner.os, "unlink", unlink)
    assert _dies(rig, runs, arm, resume=True, setup_for=_another_credential)
    monkeypatch.setattr(runner.os, "unlink", real_unlink)
    (trial,) = _left(rig)
    assert not (trial / PLACE / "session" / "stdout.jsonl").exists()
    again = _raw(rig, runs, arm, resume=True, setup_for=_another_credential)
    assert isinstance(again, BaselineError), "a session that showed a canary was run again"
    assert len(arm.calls) == 1 and SEEN in _stops(rig)


def test_the_round_s_own_record_of_a_killed_session_says_only_what_the_register_reads(
    rig: Rig,
) -> None:
    runs, _arm, raw = _stopped(rig, "visible", "killed")
    assert _why(raw) == SEEN, raw
    (kept,) = _kept_trials(rig)
    assert (kept / "harness" / "raw.json").is_file(), "nothing lies there for a scan to read"
    record = json.loads((kept / "harness" / "raw.json").read_bytes())
    assert record["held_out_seen"] is True and record["end"] == "killed"
    # The run's held-out digests, which name the version: no task, no canary, no path.
    assert set(record) == {"held_out_seen", "held_out_sha256", "end", "written_by"}
    config = load_run_config(Path(runs.trials[0].run_dir) / "run.json")
    assert record["held_out_sha256"] == list(config.held_out_sha256) != []
    assert _canary(rig) not in json.dumps(record)


def test_the_round_s_own_record_is_never_written_through_a_link(rig: Rig) -> None:
    runs, arm = _killed(rig, "visible")
    (trial,) = _left(rig)
    elsewhere = rig.root / "elsewhere"
    shutil.move(str(trial / "harness"), str(elsewhere))
    (trial / "harness").symlink_to(elsewhere)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == SEEN, raw
    assert not (elsewhere / "raw.json").exists(), "the round wrote its record through a link"
    assert NOT_MARKED in _stops(rig) and _marks(rig) == []
    assert raw.context.get("version_marked") == "false", raw.context


def test_a_record_that_lies_there_and_cannot_be_read_is_never_written_over(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_add = runner.Ledger.add

    def add(self: Any, line: dict[str, Any]) -> None:  # noqa: ANN401
        real_add(self, line)
        if line.get("because") == SEEN:
            raise Killed

    monkeypatch.setattr(runner.Ledger, "add", add)
    runs = _runs_at(rig, "visible")
    arm = Shows(shows={1: _canary(rig)})
    died = _dies(rig, runs, arm)
    monkeypatch.setattr(runner.Ledger, "add", real_add)
    assert died, "no stop was named for the canary, so nothing was there to be killed after"
    (trial,) = _left(rig)
    torn = b'{"held_out_seen": tr'
    (trial / "harness" / "raw.json").write_bytes(torn)
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    # The arm's own record, as it lies: looked at by a person, never replaced by the round's.
    assert (trial / "harness" / "raw.json").read_bytes() == torn
    assert _stops(rig) == [SEEN, NOT_MARKED] and _marks(rig) == []


def test_a_halted_session_that_showed_no_canary_is_given_no_record_and_no_mark_at_a_later_start(
    rig: Rig,
) -> None:
    runs = _runs_at(rig, "visible")
    arm = KilledShowing()
    assert _dies(rig, runs, arm)
    (trial,) = _left(rig)
    _hook_log(trial / PLACE, FOUND, REFUSED)
    raw = _raw(rig, runs, arm, resume=True)
    assert _why(raw) == "withheld_halt", raw
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert _stops(rig) == ["withheld_halt"] and _marks(rig) == []
    assert not any((p / "harness" / "raw.json").exists() for p in _kept_trials(rig))


def test_what_the_trial_s_move_refused_for_is_carried_beside_the_canary_s_stop(rig: Rig) -> None:
    runs = _runs_at(rig, "visible")
    root = Path(_held_out(rig)[0])

    def linked_in(work: Path, _harness: Path) -> None:
        # A held-out file with a second name in the session's place: the move's own refusal.
        root.mkdir(parents=True, exist_ok=True)
        (root / "held.json").write_text("{}\n")
        (work / "worktree").mkdir(exist_ok=True)
        os.link(root / "held.json", work / "worktree" / "mine.json")

    raw = _raw(rig, runs, Shows(shows={1: _canary(rig)}, left=linked_in))
    assert _why(raw) == SEEN, raw
    assert raw.context.get("after_move") == "name_outside_the_place", raw.context
    assert _stops(rig) == [SEEN, "name_outside_the_place"]
    assert len(_left(rig)) == 1 and _marks(rig) == [("raw_record", rig.made.version)]


def test_an_error_once_the_canary_s_stop_is_named_is_still_refused_for_the_canary(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the move failed in a way of its own")

    monkeypatch.setattr(runner, "_finish", fails)
    runs = _runs_at(rig, "visible")
    arm = Shows(shows={1: _canary(rig)})
    raw = _raw(rig, runs, arm)
    assert _why(raw) == SEEN, "an error after the canary's stop was named an error"
    assert _stops(rig) == [SEEN], "an entry stopped for a canary was given a second stop"
    assert raw.context.get("version_marked") == "true", raw.context
    assert len(arm.calls) == 1


def test_an_error_after_a_record_that_says_none_showed_is_an_error_as_before(rig: Rig) -> None:
    def fails(_task: Task, _answer: Path) -> dict[str, Any]:
        raise RuntimeError("the scorer failed")

    runs = _runs_at(rig, "visible")
    # The stream holds the canary; the record the arm wrote says none showed. The record is
    # what the round reads of a session that ended, here as everywhere.
    raw = _raw(rig, runs, Shows(shows={1: _canary(rig)}, says={1: False}), score=fails)
    assert _why(raw) == "error", raw
    assert _stops(rig) == ["error"] and _marks(rig) == []


# -------------------------------------------------- an arm error after the session ran


@dataclass
class ErrsAfterItsSession(KilledShowing):
    """The arm raises once its first session ran and wrote its stream: no record is written."""

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        try:
            return super().__call__(task, setup, work, cap=cap, harness=harness)
        except Killed:
            msg = "the session's tool environment changed under it"
            raise RawArmError(msg) from None


@pytest.mark.parametrize("place", PLACES)
def test_an_arm_error_after_a_session_that_showed_a_canary_is_named_for_the_canary(
    rig: Rig, place: str
) -> None:
    runs = _runs_at(rig, place)
    arm = ErrsAfterItsSession(canary=_canary(rig))
    raw = _raw(rig, runs, arm)
    assert _why(raw) == SEEN, "an error after a session that showed a canary was named an error"
    assert _stops(rig) == [SEEN]
    assert _marks(rig) == [("raw_record", rig.made.version)]
    assert raw.context.get("version_marked") == "true", raw.context
    # Left where it ran with its record of work, as an error leaves a trial.
    assert len(_left(rig)) == 1 and len(_records_of_work(rig)) == 1
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) in ("entry_stopped", "version_exposed") and len(arm.calls) == 1, again
    _removed_by_a_person(rig)
    other = StandInArm()
    once = _raw(rig, runs, other, out=rig.root / "raw-once-more", rerun_of=rig.root / "raw")
    assert isinstance(once, BaselineError) and other.calls == [], once
    assert rig.made.version in _marked_now(rig)


def test_an_arm_error_after_a_session_that_showed_no_canary_is_an_error_as_before(
    rig: Rig,
) -> None:
    runs = _runs_at(rig, "visible")
    raw = _raw(rig, runs, ErrsAfterItsSession())
    assert _why(raw) == "error", raw
    assert _stops(rig) == ["error"] and _marks(rig) == []


def test_an_arm_error_after_a_session_whose_stream_is_gone_is_an_error_as_before(
    rig: Rig,
) -> None:
    @dataclass
    class StreamGone(ErrsAfterItsSession):
        def __call__(self, task: Task, setup: RawSetup, work: Path, **how: Any) -> dict[str, Any]:  # noqa: ANN401
            try:
                return super().__call__(task, setup, work, **how)
            finally:
                (work / "session" / "stdout.jsonl").unlink(missing_ok=True)

    runs = _runs_at(rig, "visible")
    raw = _raw(rig, runs, StreamGone(canary=_canary(rig)))
    assert _why(raw) == "error", raw
    assert _stops(rig) == ["error"]


# ----------------------------------------------- a session that showed none: read as before


@pytest.mark.parametrize("place", PLACES)
def test_a_finished_session_that_showed_no_canary_is_counted_as_before(
    rig: Rig, place: str
) -> None:
    runs = _runs_at(rig, place)
    arm = Shows()
    raw = _raw(rig, runs, arm)
    assert not isinstance(raw, BaselineError), raw.context
    assert len(_trial_lines(rig)) == len(arm.calls) == len(runs.trials)
    assert all("reason" not in line for line in _trial_lines(rig))
    assert _marks(rig) == [] and _marked_now(rig) == frozenset()
    assert _records_of_work(rig) == []


@pytest.mark.parametrize("place", PLACES)
def test_a_killed_session_that_showed_no_canary_is_run_again_as_before(
    rig: Rig, place: str
) -> None:
    runs = _runs_at(rig, place)
    arm = KilledShowing()
    assert _dies(rig, runs, arm)
    raw = _raw(rig, runs, arm, resume=True)
    assert not isinstance(raw, BaselineError), raw.context
    assert _kinds(rig)[:3] == [("started", None), ("killed", None), ("started", None)]
    assert _stops(rig) == [] and _marks(rig) == []
    # No record of the round's own in a killed session's directory that showed nothing.
    killed = [p for p in _kept_trials(rig) if p.name.endswith("-1")]
    assert killed and not any((p / "harness" / "raw.json").exists() for p in killed)


def test_a_record_that_says_no_canary_was_looked_for_is_read_as_before(rig: Rig) -> None:
    # On a visible task nothing of its own can show; the trial is counted, and nothing stops.
    runs = _runs_at(rig, "visible")
    raw = _raw(rig, runs, Shows(says={1: None}))
    assert not isinstance(raw, BaselineError), raw.context
    assert _stops(rig) == [] and _marks(rig) == []
    assert all("reason" not in line for line in _trial_lines(rig))


def test_a_protected_record_that_says_no_canary_was_looked_for_is_excluded_as_before(
    rig: Rig,
) -> None:
    runs = _runs_at(rig, "protected")
    raw = _raw(rig, runs, Shows(says={1: None}))
    assert not isinstance(raw, BaselineError), raw.context
    assert _stops(rig) == []
    (line,) = _trial_lines(rig)
    assert str(line.get("reason", "")).startswith("held_out_seen: the task is held out"), line
