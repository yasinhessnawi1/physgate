"""A second session is given only on proof that the first showed nothing.

A raw trial is run once more (``--rerun-of``, and after a harness re-run ``--replaces``) only
where the earlier round's own ledger, or the record it kept, proves two things of the entry's
session: what it left was read and shows no held-out canary and no halt (its record; or, where
it left none, its stream, read whole; or nothing of a session at all), and the withheld-file
survey was taken over held-out roots that were all there and found nothing. Before, the once
more was given unless some check objected, and each thing nobody had read let it through:

- **a stream that cannot be read is no "none showed".** An error over a session whose stream had
  no permission, or was a link, named an ``error``; the round later read the canary itself,
  removed the stream, and still gave the once more. Now the start is refused for the stream, no
  stop is named, and the next start reads it. A stream that is gone can never be read: the stop
  says so, and the trial is never run once more;
- **what the round's own clearing reads is acted on.** Where the mark the clearing left says a
  canary showed, the entry is stopped for the canary and marked, wherever it stood;
- **an error named before anything was read frees nothing.** A stop line that does not say what
  was read (one written by other code, or by hand) gives no once more;
- **a survey over a root that is not there was not taken.** It kept a count of none, which
  freed the once more; so did a survey taken once the session's own place was removed;
- **a session that ended is never cleared as one a kill left**, whichever stop it stands under;
- **a record that will never read says the way out**, and a resume after a person removed the
  trial names it not kept, never a session a kill left to be run again;
- **a clearing that is not made says so on the ledger.**

And the ordinary cases keep their once more exactly as before: an error before any session, an
error after a session that ran, an error once the record was written, a pair that differs, and
a harness re-run.
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from round_rig import Rig, StandInArm, make_rig
from test_a_canary_in_any_raw_session_s_stream_stops_the_round_and_the_round_itself_marks_the_version import (  # noqa: E501
    ErrsAfterItsSession as ErrsAfterShowing,
)
from test_a_canary_in_any_raw_session_s_stream_stops_the_round_and_the_round_itself_marks_the_version import (  # noqa: E501
    Shows,
    _canary,
    _dies,
    _killed,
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
    _why,
)
from test_a_session_that_halted_on_the_withheld_file_check_is_never_given_a_second_session_whatever_else_went_wrong import (  # noqa: E501
    ErrsAfterItsSession,
)
from test_an_error_never_hides_what_a_session_showed_and_what_could_not_be_surveyed_is_no_finding import (  # noqa: E501
    _planted,
    _there,
)
from test_no_raw_trial_is_given_a_second_session_once_its_score_is_written import (
    _superseded_and_its_re_run,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.cli import replaced_run
from physgate.evaluation.baseline.runner import BaselineError
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import PLACE, work_root
from physgate.orchestrator.dispatch import mark_shown, read_shown

SEEN = "held_out_seen"
NOT_SURVEYED = "left_survey_not_taken"
STREAM_UNREAD = "stream_unread"
#: Where the stop says nothing of what was read, whatever the session left.
NOTHING_READ = "nothing_read"
#: A round is refused at its start while a held-out root of its runs is away.
ROOT_AWAY = "held_out_root_away"
RECORD_UNREAD = "record_unread"
NOT_KEPT = "trial_not_kept"
PLACES = ["protected", "visible"]


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _bad_setup(_config: Any, _role: Any) -> Any:  # noqa: ANN401
    raise RuntimeError("the setup failed in a way of its own")


def _once_more(rig: Rig, runs: Any, name: str = "raw-once-more", **how: Any) -> tuple[Any, Any]:  # noqa: ANN401
    other = StandInArm()
    once = _raw(rig, runs, other, out=rig.root / name, rerun_of=rig.root / "raw", **how)
    return once, other


def _cleared_away(rig: Rig) -> None:
    """The trial, whatever its place holds, and its record of work: removed by a person."""
    _removed_by_a_person(rig)
    for left in work_root(rig.made.store, "control").iterdir():
        shutil.rmtree(left)


def _lines(rig: Rig, kind: str) -> list[dict[str, Any]]:
    return [x for x in _ledger(rig) if x["kind"] == kind]


def _stop_line(rig: Rig, because: str) -> dict[str, Any]:
    (line,) = [x for x in _lines(rig, "stopped") if x.get("because") == because]
    return line


def _sdir(rig: Rig) -> Path:
    (trial,) = _left(rig)
    return trial / PLACE / "session"


def _by_hand(rig: Rig, line: dict[str, Any]) -> None:
    """A ledger line as other code would have written it: appended as the ledger writes one."""
    with (rig.root / "raw" / "ledger.jsonl").open("a") as out:
        out.write(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n")


#: An ``error`` stop as it was named before a stop said what had been read of its session.
BARE_ERROR = {"kind": "stopped", "index": 0, "session": 1, "because": "error", "error": "X"}


def _words(refusal: Any) -> str:  # noqa: ANN401
    return " ".join(str(refusal).split())


def _refused_with_no_session(once: Any, other: Any, why: str) -> None:  # noqa: ANN401
    assert isinstance(once, BaselineError), f"a second session was given: {once!r}"
    assert other.calls == [], "a second session ran"
    assert _why(once) == why, once.context


# ------------------------------------------------ a stream that cannot be read is no "none showed"


@dataclass
class ErrsWithItsStreamClosed(ErrsAfterShowing):
    """The arm raises once its session ran; its stream, a canary in it, has no permission then."""

    closed: Any = None

    def __call__(self, task: Any, setup: Any, work: Path, **how: Any) -> Any:  # noqa: ANN401
        first = not self.calls
        try:
            return super().__call__(task, setup, work, **how)
        finally:
            if first:
                stream = work / "session" / "stdout.jsonl"
                self.closed = (stream, stream.stat().st_mode)
                stream.chmod(0)

    def opened(self) -> None:
        self.closed[0].chmod(self.closed[1])


@pytest.mark.parametrize("place", PLACES)
def test_an_error_over_a_stream_that_cannot_be_read_names_no_stop_and_the_next_start_reads_it(
    rig: Rig, place: str
) -> None:
    runs = _runs_at(rig, place)
    arm = ErrsWithItsStreamClosed(canary=_canary(rig))
    try:
        first = _raw(rig, runs, arm)
    finally:
        arm.opened()
    assert _why(first) == STREAM_UNREAD, f"an error was named over an unread stream: {first!r}"
    assert first.context["session_started"] == "true"
    assert _stops(rig) == [], "a stop was named for a session nobody could read"
    assert "is read when the round is next started" in _words(first)
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == SEEN, again
    assert _stops(rig) == [SEEN] and len(_marks(rig)) == 1
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [] and len(arm.calls) == 1


def test_a_killed_session_s_stream_that_cannot_be_read_under_an_early_error_names_no_stop(
    rig: Rig,
) -> None:
    runs, arm = _killed(rig, "visible")
    stream = _sdir(rig) / "stdout.jsonl"
    mode = stream.stat().st_mode
    stream.chmod(0)
    try:
        first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    finally:
        stream.chmod(mode)
    assert _why(first) == STREAM_UNREAD, first
    assert _stops(rig) == []
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == SEEN and _stops(rig) == [SEEN], again
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [] and len(arm.calls) == 1


def test_a_stream_that_is_a_link_is_never_read_as_one_that_showed_nothing(rig: Rig) -> None:
    runs, arm = _killed(rig, "visible")
    stream = _sdir(rig) / "stdout.jsonl"
    elsewhere = rig.root / "elsewhere.jsonl"
    elsewhere.write_text(stream.read_text())
    stream.unlink()
    stream.symlink_to(elsewhere)
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == STREAM_UNREAD, first
    assert _stops(rig) == []
    assert stream.is_symlink() and _canary(rig) in elsewhere.read_text()
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [] and len(arm.calls) == 1


def test_a_stream_that_never_reads_says_the_way_out_and_is_never_a_killed_session_s(
    rig: Rig,
) -> None:
    runs, arm = _killed(rig, "visible")
    stream = _sdir(rig) / "stdout.jsonl"
    elsewhere = rig.root / "elsewhere.jsonl"
    elsewhere.write_text(stream.read_text())
    stream.unlink()
    stream.symlink_to(elsewhere)
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == STREAM_UNREAD, first
    words = _words(first)
    assert "a person removes the trial and its record of work" in words, words
    assert "no verdict" in words, words
    # The way out, taken: one resume names the trial, and no session is run in its place.
    _removed_by_a_person(rig)
    after = _raw(rig, runs, arm, resume=True)
    assert _why(after) == NOT_KEPT, f"the entry was taken for a session a kill left: {after!r}"
    assert _stops(rig) == [NOT_KEPT] and len(arm.calls) == 1
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == []


def test_a_stream_that_reads_again_is_a_killed_session_s_as_before(rig: Rig) -> None:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    stream = _sdir(rig) / "stdout.jsonl"
    mode = stream.stat().st_mode
    stream.chmod(0)
    try:
        first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    finally:
        stream.chmod(mode)
    assert _why(first) == STREAM_UNREAD, first
    after = _raw(rig, runs, arm, resume=True)
    assert not isinstance(after, BaselineError), (
        f"a clean killed session was not run again: {after!r}"
    )
    assert len(arm.calls) == 2


def test_a_start_refused_for_an_unread_stream_still_removes_the_credential_s_files(
    rig: Rig,
) -> None:
    runs, arm = _killed(rig, "visible")
    planted = _planted(rig)
    stream = planted["stdout"]
    mode = stream.stat().st_mode
    stream.chmod(0)
    try:
        first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    finally:
        stream.chmod(mode)
    assert _why(first) == STREAM_UNREAD, first
    assert "key" not in _there(planted) and "login" not in _there(planted), _there(planted)
    assert "stdout" in _there(planted), "the stream nobody read was removed"


def test_a_place_emptied_since_the_kill_is_not_read_as_a_session_that_never_ran(rig: Rig) -> None:
    # Nothing of a session proves nothing where the round did not see the arm raise: the
    # session a kill left showed a canary, and a person has removed its place since.
    runs, arm = _killed(rig, "visible")
    (trial,) = _left(rig)
    shutil.rmtree(trial / PLACE)
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == "error", first
    assert _stop_line(rig, "error").get("read") == "session_gone"
    _cleared_away(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, STREAM_UNREAD)
    assert len(arm.calls) == 1


@dataclass
class ErrsWithItsStreamGone(ErrsAfterItsSession):
    """The arm raises once its session ran and left its process facts; its stream is gone."""

    def __call__(self, task: Any, setup: Any, work: Path, **how: Any) -> Any:  # noqa: ANN401
        first = not self.calls
        try:
            return super().__call__(task, setup, work, **how)
        finally:
            if first:
                (work / "session" / "stdout.jsonl").unlink()


@pytest.mark.parametrize("place", PLACES)
def test_a_session_that_ran_and_whose_stream_is_gone_is_never_run_once_more(
    rig: Rig, place: str
) -> None:
    runs = _runs_at(rig, place)
    arm = ErrsWithItsStreamGone(facts=True)
    first = _raw(rig, runs, arm)
    assert _why(first) == "error" and _stops(rig) == ["error"], first
    assert _stop_line(rig, "error").get("read") == "stream_gone"
    words = _words(first)
    assert "never run once more" in words and "no verdict" in words, words
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, STREAM_UNREAD)
    assert "no verdict" in _words(once), _words(once)
    assert len(arm.calls) == 1


# ------------------------------------------------ what the clearing's own scan reads is acted on


def _killed_clean(rig: Rig) -> tuple[Any, WiredThenKilled]:
    runs = _first_place(rig)
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, runs, arm)
    return runs, arm


def _killed_showing_under_a_bare_error(rig: Rig, place: str) -> tuple[Any, Any]:
    """A killed session whose stream shows a canary, under an error nobody read anything for."""
    runs, arm = _killed(rig, place)
    _by_hand(rig, BARE_ERROR)
    return runs, arm


@pytest.mark.parametrize("place", PLACES)
def test_a_canary_the_clearing_s_own_scan_finds_stops_the_entry_for_the_canary_and_marks_it(
    rig: Rig, place: str
) -> None:
    runs, arm = _killed_showing_under_a_bare_error(rig, place)
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), again
    assert _stops(rig) == ["error", SEEN], "the clearing read a canary and the entry stayed error"
    assert read_shown(_sdir(rig)) == (True, False)
    assert len(_marks(rig)) == 1, "the canary the clearing read was not marked"
    assert _lines(rig, "left_cleared")[-1]["cleared"] is True
    # Named before the stream that showed it was removed, never only where the entry is come to.
    kinds = [(x["kind"], x.get("because", x.get("cleared"))) for x in _ledger(rig)]
    assert kinds.index(("stopped", SEEN)) < kinds.index(("left_cleared", True)), kinds
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [] and len(arm.calls) == 1


def test_the_mark_a_clearing_left_is_read_where_the_entry_is_next_come_to(rig: Rig) -> None:
    # As a clearing that read the canary and named nothing left it: the mark, no stream, and
    # a line that says the place is cleared.
    runs, arm = _killed_showing_under_a_bare_error(rig, "visible")
    sdir = _sdir(rig)
    mark_shown(sdir, held_out=True)
    (sdir / "stdout.jsonl").unlink()
    cleared = {"kind": "left_cleared", "index": 0, "session": 1, "cleared": True}
    _by_hand(rig, {**cleared, "streams_removed": True})
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), again
    assert _stops(rig) == ["error", SEEN], "the mark was there and the entry stayed error"
    assert len(_marks(rig)) == 1
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == [] and len(arm.calls) == 1


def test_a_stream_that_shows_under_an_early_error_is_the_canary_s_stop(rig: Rig) -> None:
    runs, arm = _killed(rig, "visible")
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == SEEN, f"an error was named over a stream that shows a canary: {first!r}"
    assert _stops(rig) == [SEEN] and len(_marks(rig)) == 1


def test_the_mark_beside_a_session_is_read_under_an_error_whose_stream_is_gone(rig: Rig) -> None:
    runs, arm = _killed(rig, "visible")
    sdir = _sdir(rig)
    mark_shown(sdir, held_out=True)
    (sdir / "stdout.jsonl").unlink()
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == SEEN, f"the mark was there and an error was named: {first!r}"
    assert _stops(rig) == [SEEN] and len(_marks(rig)) == 1


def test_an_error_over_a_place_a_person_removed_is_never_run_once_more(rig: Rig) -> None:
    runs, arm = _killed_clean(rig)
    _cleared_away(rig)
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == "error", first
    assert _stop_line(rig, "error").get("read") == "place_gone"
    assert "no verdict" in _words(first), _words(first)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, STREAM_UNREAD)
    assert len(arm.calls) == 1


# ------------------------------------------------ an error named before anything was read


def test_an_error_stop_that_does_not_say_what_was_read_gives_no_once_more(rig: Rig) -> None:
    runs, arm = _killed_clean(rig)
    _by_hand(rig, BARE_ERROR)
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, NOTHING_READ)
    words = _words(once)
    assert "no verdict" in words and str(rig.root) not in words, words
    assert len(arm.calls) == 1


def test_an_error_stop_over_a_record_nobody_read_gives_no_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _runs_at(rig, "visible")
    arm = Shows(shows={1: _canary(rig)})

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(runner, "_after_session", dies)
        assert _dies(rig, runs, arm)
    _by_hand(rig, BARE_ERROR)
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), again
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError), "a session whose record says a canary showed ran again"
    assert other.calls == [] and len(arm.calls) == 1


def test_a_harness_re_run_gives_no_once_more_over_an_error_nobody_read_anything_for(
    rig: Rig,
) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    new_runs = runner.RunSet.model_validate_json(one.read_bytes())
    arm = WiredThenKilled()
    with pytest.raises(Killed):
        _raw(rig, earlier_runs, arm)
    _by_hand(rig, BARE_ERROR)
    _raw(rig, earlier_runs, arm, resume=True)
    _removed_by_a_person(rig)
    once, other = _once_more(rig, new_runs, replaces=replaced_run(one))
    _refused_with_no_session(once, other, NOTHING_READ)
    assert len(arm.calls) == 1


def test_a_harness_re_run_gives_no_once_more_over_a_stream_that_was_gone(rig: Rig) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    new_runs = runner.RunSet.model_validate_json(one.read_bytes())
    arm = ErrsWithItsStreamGone(facts=True)
    first = _raw(rig, earlier_runs, arm)
    assert _why(first) == "error", first
    _removed_by_a_person(rig)
    once, other = _once_more(rig, new_runs, replaces=replaced_run(one))
    _refused_with_no_session(once, other, STREAM_UNREAD)
    assert len(arm.calls) == 1


# ------------------------------------------------ a survey over a root that is not there


@dataclass
class ErrsWithARootAway(ErrsAfterItsSession):
    """The arm raises once its session ran, a held-out root not there at that moment."""

    root: Path | None = None
    aside: Path | None = None

    def __call__(self, task: Any, setup: Any, work: Path, **how: Any) -> Any:  # noqa: ANN401
        first = not self.calls
        try:
            return super().__call__(task, setup, work, **how)
        finally:
            if first and self.root is not None and self.aside is not None:
                self.root.rename(self.aside)

    def back(self) -> None:
        if self.root is not None and self.aside is not None and self.aside.exists():
            self.aside.rename(self.root)


def _a_root(rig: Rig) -> Path:
    """A held-out root of the run that is not the store's work root or withheld root."""
    (root,) = [Path(r) for r in _held_out(rig) if Path(r).name == "held_out"]
    return root


def test_a_held_out_root_that_is_not_there_when_the_error_comes_is_a_survey_not_taken(
    rig: Rig,
) -> None:
    runs = _first_place(rig)
    arm = ErrsWithARootAway(facts=True, root=_a_root(rig), aside=rig.root / "root-aside")
    try:
        first = _raw(rig, runs, arm)
    finally:
        arm.back()
    assert _why(first) == "error", first
    assert _stop_line(rig, "error").get("survey") == "not_taken", (
        "a survey over a root that was not there was read as taken"
    )
    assert first.context.get("survey") == "not_taken", first.context
    assert _lines(rig, "left_surveyed") == []


def _owed(rig: Rig) -> tuple[Any, Any]:
    """An error whose session's survey could not be taken: a root had no permission then."""
    runs = _first_place(rig)
    root = _a_root(rig)
    mode = root.stat().st_mode

    @dataclass
    class Closes(ErrsAfterItsSession):
        def __call__(self, task: Any, setup: Any, work: Path, **how: Any) -> Any:  # noqa: ANN401
            first = not self.calls
            try:
                return super().__call__(task, setup, work, **how)
            finally:
                if first:
                    root.chmod(0)

    arm = Closes(facts=True)
    try:
        first = _raw(rig, runs, arm)
    finally:
        root.chmod(mode)
    assert _why(first) == "error" and first.context.get("survey") == "not_taken", first
    return runs, arm


def test_an_owed_survey_taken_while_a_held_out_root_is_not_there_keeps_no_count(rig: Rig) -> None:
    runs, arm = _owed(rig)
    root, aside = _a_root(rig), rig.root / "root-aside"
    root.rename(aside)
    try:
        again = _raw(rig, runs, arm, resume=True)
    finally:
        aside.rename(root)
    assert _lines(rig, "left_surveyed") == [], "a count was kept with a held-out root not there"
    # Said at the round's start, by the root and the way out, before any survey is asked for.
    assert _why(again) == ROOT_AWAY and str(root) in str(again), again
    # The root back: the survey is taken, and what it kept says the roots were all there.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert len(_lines(rig, "left_surveyed")) == 1, "no survey, or more than one, is kept"
    (kept,) = _lines(rig, "left_surveyed")
    assert kept["found"] == 0 and kept.get("roots") == "all_there", kept
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), f"a survey taken clean freed nothing: {once!r}"
    assert len(other.calls) == 1


def test_an_owed_survey_is_not_taken_once_the_session_s_own_place_is_removed(rig: Rig) -> None:
    runs, arm = _owed(rig)
    (trial,) = _left(rig)
    shutil.rmtree(trial / PLACE)
    again = _raw(rig, runs, arm, resume=True)
    assert _lines(rig, "left_surveyed") == [], "a count was kept with the session's place gone"
    assert _why(again) == NOT_SURVEYED, again
    _cleared_away(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, NOT_SURVEYED)
    assert len(arm.calls) == 1


def test_a_count_kept_without_saying_the_roots_were_all_there_frees_nothing(rig: Rig) -> None:
    runs, arm = _owed(rig)
    _by_hand(rig, {"kind": "left_surveyed", "index": 0, "session": 1, "found": 0})
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, NOT_SURVEYED)
    assert len(arm.calls) == 1


# ------------------------------------------------ the check after a pair's move


def _differs(*_a: Any, **_k: Any) -> list[str]:  # noqa: ANN401
    return ["reportable: x"]


def test_a_pair_s_once_more_waits_for_the_check_after_its_move_to_read_clean(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _runs_at(rig, "visible")
    arm = StandInArm()

    def unsure(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        msg = "the held-out roots hold an entry the tripwire cannot be sure of"
        raise BaselineError(msg, refused_because="withheld_file_unsure", found="1")

    with monkeypatch.context() as patch:
        patch.setattr(runner, "differences", _differs)
        patch.setattr(runner, "_withheld_clean", unsure)
        first = _raw(rig, runs, arm)
    assert isinstance(first, BaselineError) and _stops(rig) == ["pair"], first
    assert _lines(rig, "left_surveyed") == []
    _removed_by_a_person(rig)
    once, other = _once_more(rig, runs, name="once-0")
    _refused_with_no_session(once, other, NOT_SURVEYED)
    # The earlier round resumed, the store clean: the check is made where the entry is come to.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert len(_lines(rig, "left_surveyed")) == 1, "no survey, or more than one, is kept"
    (kept,) = _lines(rig, "left_surveyed")
    assert kept["found"] == 0 and kept.get("roots") == "all_there", kept
    once, other = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), once
    assert len(other.calls) == 1 and len(arm.calls) == 1


def test_a_check_after_a_pair_s_move_made_with_a_held_out_root_away_keeps_nothing(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every held-out root of this rig is the store's own, and the check itself refuses with
    # one of those away (the register cannot be read). A root outside the store has no such
    # second look, so the fact is given as it would read with one away.
    runs = _runs_at(rig, "visible")
    arm = StandInArm()
    with monkeypatch.context() as patch:
        patch.setattr(runner, "differences", _differs)
        real = runner._roots_away

        def away(held_out: Any, roots: Any) -> list[str]:  # noqa: ANN401
            # Away where the check after the move asks, and nowhere else.
            asked_by = sys._getframe(1).f_code.co_name
            return (
                ["a root outside the store"]
                if asked_by == "_checked_then"
                else real(held_out, roots)
            )

        patch.setattr(runner, "_roots_away", away)
        first = _raw(rig, runs, arm)
    assert _why(first) == "pair_differs" and _stops(rig) == ["pair"], first
    assert _lines(rig, "left_surveyed") == [], "a check with a root away was kept as clean"
    once, other = _once_more(rig, runs, name="once-0")
    _refused_with_no_session(once, other, NOT_SURVEYED)
    # The roots all there again: the earlier round's resume makes the check and keeps it.
    again = _raw(rig, runs, arm, resume=True)
    assert _why(again) == "entry_stopped", again
    assert len(_lines(rig, "left_surveyed")) == 1, "the check was not made again"
    once, other = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), once
    assert len(other.calls) == 1 and len(arm.calls) == 1


# ------------------------------------------------ a session that ended is not cleared again


def _errs(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
    raise RuntimeError("an error of its own")


@pytest.mark.parametrize("stop", ["error", "pair", "scored_under_a_bare_error"])
def test_an_ended_session_whose_record_a_person_removed_is_not_cleared_as_one_a_kill_left(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, stop: str
) -> None:
    runs = _runs_at(rig, "visible")
    arm = StandInArm()

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    if stop == "error":
        with monkeypatch.context() as patch:
            patch.setattr(runner, "_after_session", dies)
            assert _dies(rig, runs, arm)
        first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    elif stop == "pair":
        with monkeypatch.context() as patch:
            patch.setattr(runner, "differences", _differs)
            patch.setattr(runner, "_finish", _errs)
            first = _raw(rig, runs, arm)
    else:
        # Scored, the round killed before it named anything; then a stop that says nothing.
        with monkeypatch.context() as patch:
            patch.setattr(runner, "differences", dies)
            assert _dies(rig, runs, arm)
        _by_hand(rig, BARE_ERROR)
        first = BaselineError("as other code named it")
        stop = "error"
    assert isinstance(first, BaselineError) and _stops(rig) == [stop], first
    (trial,) = _left(rig)
    stream = trial / PLACE / "session" / "stdout.jsonl"
    assert stream.exists()
    (trial / "harness" / "raw.json").unlink()
    again = _raw(rig, runs, arm, resume=True)
    assert isinstance(again, BaselineError), again
    assert stream.exists(), "the stream of a session that ended was removed"
    assert _lines(rig, "left_cleared") == []


# ------------------------------------------------ a record that will never read


def _ended_with_a_cut_record(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any, Path]:
    runs = _runs_at(rig, "visible")
    arm = StandInArm()

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(runner, "_after_session", dies)
        assert _dies(rig, runs, arm)
    (record,) = rig.made.store.glob("**/harness/raw.json")
    record.write_text("{")
    return runs, arm, record


def _says_the_way_out(refusal: Any) -> None:  # noqa: ANN401
    assert _why(refusal) == RECORD_UNREAD, refusal
    words = _words(refusal)
    assert "a person removes the trial and its record of work" in words, words
    assert "no verdict" in words, words


@pytest.mark.parametrize("start", ["raises_early", "plain"])
def test_a_record_that_will_never_read_says_the_way_out_and_is_never_a_killed_session_s(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, start: str
) -> None:
    runs, arm, _record = _ended_with_a_cut_record(rig, monkeypatch)
    how = {"setup_for": _bad_setup} if start == "raises_early" else {}
    _says_the_way_out(_raw(rig, runs, arm, resume=True, **how))
    assert _stops(rig) == []
    _removed_by_a_person(rig)
    after = _raw(rig, runs, arm, resume=True)
    assert _why(after) == NOT_KEPT, f"the entry was taken for a session a kill left: {after!r}"
    assert _stops(rig) == [NOT_KEPT] and len(arm.calls) == 1
    once, other = _once_more(rig, runs)
    assert isinstance(once, BaselineError) and other.calls == []


def test_a_cut_record_removed_alone_does_not_make_its_session_one_a_kill_left(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm, record = _ended_with_a_cut_record(rig, monkeypatch)
    _says_the_way_out(_raw(rig, runs, arm, resume=True))
    record.unlink()
    after = _raw(rig, runs, arm, resume=True)
    assert _why(after) == NOT_KEPT, f"a session that ended was run a second time: {after!r}"
    assert len(arm.calls) == 1


def test_an_error_over_a_record_that_was_unread_and_is_gone_is_never_run_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm, record = _ended_with_a_cut_record(rig, monkeypatch)
    _says_the_way_out(_raw(rig, runs, arm, resume=True))
    record.unlink()
    first = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    assert _why(first) == "error", first
    assert _stop_line(rig, "error").get("read") == "record_gone", (
        "the stream was read in the place of a record that had been there"
    )
    _cleared_away(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, STREAM_UNREAD)
    assert len(arm.calls) == 1


def test_a_record_unreadable_for_a_moment_is_read_at_the_next_start_and_the_trial_recorded(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = _runs_at(rig, "visible")
    arm = StandInArm()

    def dies(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(runner, "_after_session", dies)
        assert _dies(rig, runs, arm)
    (record,) = rig.made.store.glob("**/harness/raw.json")
    mode = record.stat().st_mode
    record.chmod(0)
    try:
        first = _raw(rig, runs, arm, resume=True)
    finally:
        record.chmod(mode)
    assert _why(first) == RECORD_UNREAD, first
    after = _raw(rig, runs, arm, resume=True)
    assert not isinstance(after, BaselineError), after
    assert len(arm.calls) == 1


# ------------------------------------------------ a clearing that is not made says so


def test_a_place_left_uncleared_for_a_record_that_cannot_be_read_is_said_on_the_ledger_once(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, arm, _record = _ended_with_a_cut_record(rig, monkeypatch)
    _by_hand(rig, BARE_ERROR)
    for _ in range(2):
        again = _raw(rig, runs, arm, resume=True)
        assert isinstance(again, BaselineError), again
    assert [x["cleared"] for x in _lines(rig, "left_cleared")] == [RECORD_UNREAD]


def test_an_entry_passed_over_for_a_run_record_that_cannot_be_read_is_said_on_the_ledger_once(
    rig: Rig,
) -> None:
    runs, arm = _killed_clean(rig)
    _by_hand(rig, BARE_ERROR)
    run_record = Path(runs.trials[0].run_dir) / "run.json"
    mode = run_record.stat().st_mode
    run_record.chmod(0)
    try:
        for _ in range(2):
            with pytest.raises(Exception):  # noqa: B017, PT011 - whatever the start ends in
                run = _raw(rig, runs, arm, resume=True)
                if isinstance(run, Exception):
                    raise run
    finally:
        run_record.chmod(mode)
    assert [x["cleared"] for x in _lines(rig, "left_cleared")] == ["run_unread"]


def test_the_words_over_a_failed_mark_do_not_say_nothing_is_removed_where_the_round_cleared(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def scan_fails(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise OSError("the disk is full")

    runs, arm = _killed(rig, "visible")
    monkeypatch.setattr(exposure, "scan_exposures", scan_fails)
    raw = _raw(rig, runs, arm, resume=True, setup_for=_bad_setup)
    monkeypatch.undo()
    assert _why(raw) == SEEN and raw.context.get("version_marked") == "false", raw
    assert not (_sdir(rig) / "stdout.jsonl").exists(), "the row's premise: the streams are gone"
    words = _words(raw)
    assert "nothing is removed" not in words, words
    assert "a person removes nothing" in words, words
    assert "the round itself has cleared the session's own streams" in words, words
    assert words.index("`tiers mark-exposed`") < words.index("`tiers scan-exposures --roots`")


# ------------------------------------------------ the ordinary cases keep their once more


def _score_raises(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
    raise RuntimeError("the scorer failed in a way of its own")


def _stopped_in_an_ordinary_way(
    rig: Rig, how: str, monkeypatch: pytest.MonkeyPatch, runs: Any = None
) -> tuple[Any, Any, Any]:
    runs = _runs_at(rig, "visible") if runs is None else runs
    if how == "error_before_any_session":
        arm: Any = StandInArm(raises={1: RuntimeError("the arm failed before it made anything")})
        first = _raw(rig, runs, arm)
    elif how == "error_after_a_session_that_ran":
        arm = ErrsAfterItsSession(facts=True)
        first = _raw(rig, runs, arm)
    elif how == "error_after_a_session_that_left_no_process_facts":
        arm = ErrsAfterItsSession()
        first = _raw(rig, runs, arm)
    elif how == "error_once_its_record_was_written":
        arm = StandInArm()
        first = _raw(rig, runs, arm, score=_score_raises)
    elif how == "pins":
        arm = StandInArm()
        with monkeypatch.context() as patch:
            # As if an earlier entry of the round had been recorded under other pins.
            patch.setattr(runner, "_first_pins", lambda *_a, **_k: {"other": "pins"})
            first = _raw(rig, runs, arm)
    else:
        assert how == "pair"
        arm = StandInArm()
        with monkeypatch.context() as patch:
            patch.setattr(runner, "differences", _differs)
            first = _raw(rig, runs, arm)
    assert isinstance(first, BaselineError), first
    return runs, arm, first


ORDINARY = [
    "error_before_any_session",
    "error_after_a_session_that_ran",
    "error_after_a_session_that_left_no_process_facts",
    "error_once_its_record_was_written",
    "pair",
    "pins",
]


@pytest.mark.parametrize("how", ORDINARY)
def test_a_first_session_read_whole_that_showed_nothing_keeps_its_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    runs, arm, _first = _stopped_in_an_ordinary_way(rig, how, monkeypatch)
    assert _stops(rig) == [how if how in ("pair", "pins") else "error"]
    _cleared_away(rig)
    once, other = _once_more(rig, runs)
    assert not isinstance(once, BaselineError), f"an ordinary once more was refused: {once!r}"
    assert len(other.calls) == 1 and len(arm.calls) == 1


@pytest.mark.parametrize("how", ORDINARY)
def test_a_harness_re_run_s_once_more_is_kept_over_a_first_session_that_showed_nothing(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    new_runs = runner.RunSet.model_validate_json(one.read_bytes())
    _runs, arm, _first = _stopped_in_an_ordinary_way(rig, how, monkeypatch, earlier_runs)
    _cleared_away(rig)
    once, other = _once_more(rig, new_runs, replaces=replaced_run(one))
    assert not isinstance(once, BaselineError), f"an ordinary once more was refused: {once!r}"
    assert len(other.calls) == 1 and len(arm.calls) == 1


def test_a_recorded_trial_s_once_more_after_a_harness_re_run_is_kept(rig: Rig) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    new_runs = runner.RunSet.model_validate_json(one.read_bytes())
    arm = StandInArm()
    first = _raw(rig, earlier_runs, arm)
    assert not isinstance(first, BaselineError), first
    once, other = _once_more(rig, new_runs, replaces=replaced_run(one))
    assert not isinstance(once, BaselineError), once
    assert len(other.calls) == 1


def test_a_recorded_trial_whose_kept_record_cannot_be_read_gets_no_once_more(rig: Rig) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    new_runs = runner.RunSet.model_validate_json(one.read_bytes())
    first = _raw(rig, earlier_runs, StandInArm())
    assert not isinstance(first, BaselineError), first
    (record,) = [*rig.made.store.glob("**/harness/raw.json"), *rig.root.glob("raw/**/raw.json")]
    record.write_text("{")
    once, other = _once_more(rig, new_runs, replaces=replaced_run(one))
    _refused_with_no_session(once, other, RECORD_UNREAD)


@pytest.mark.parametrize("says", [SEEN, "withheld_halt"])
def test_a_recorded_trial_whose_kept_record_says_it_showed_or_halted_gets_no_once_more(
    rig: Rig, says: str
) -> None:
    earlier_runs, one = _superseded_and_its_re_run(rig)
    new_runs = runner.RunSet.model_validate_json(one.read_bytes())
    first = _raw(rig, earlier_runs, StandInArm())
    assert not isinstance(first, BaselineError), first
    (record,) = [*rig.made.store.glob("**/harness/raw.json"), *rig.root.glob("raw/**/raw.json")]
    said = json.loads(record.read_text())
    record.write_text(json.dumps({**said, says: True}))
    once, other = _once_more(rig, new_runs, replaces=replaced_run(one))
    assert isinstance(once, BaselineError) and other.calls == [], once


# ------------------------------------------------ what each stop says was read


@pytest.mark.parametrize(
    ("how", "read", "survey"),
    [
        ("error_before_any_session", "no_session", "never_ran"),
        ("error_after_a_session_that_ran", "stream", "clean"),
        # A stream that holds anything is a session that ran, process facts or none.
        ("error_after_a_session_that_left_no_process_facts", "stream", "clean"),
        ("error_once_its_record_was_written", "record", "clean"),
        ("pair", "record", None),
        ("pins", "record", None),
    ],
)
def test_a_stop_a_trial_is_run_once_more_for_says_what_was_read_of_its_session(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str, read: str, survey: str | None
) -> None:
    _stopped_in_an_ordinary_way(rig, how, monkeypatch)
    (line,) = _lines(rig, "stopped")
    assert (line.get("read"), line.get("survey")) == (read, survey), line
    if how in ("pair", "pins"):
        assert len(_lines(rig, "left_surveyed")) == 1, "the check after the move is not kept"
        (kept,) = _lines(rig, "left_surveyed")
        assert kept["found"] == 0 and kept.get("roots") == "all_there", kept


def test_a_scored_session_is_not_surveyed_under_an_error(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Its trial is settled from its files by the round's resume: nothing found in the store
    # now may change how it is recorded, and its stop says nothing of a survey.
    runs = _runs_at(rig, "visible")
    found = _a_root(rig) / "left-beneath"

    def errs_with_something_in_the_store(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        found.symlink_to(rig.root)
        raise RuntimeError("an error of its own")

    with monkeypatch.context() as patch:
        patch.setattr(runner, "differences", errs_with_something_in_the_store)
        first = _raw(rig, runs, StandInArm())
    found.unlink()
    assert isinstance(first, BaselineError) and _stops(rig) == ["error_after_score"], first
    line = _stop_line(rig, "error_after_score")
    assert line.get("read") == "record" and "survey" not in line, line


@pytest.mark.parametrize("field", ["read", "survey"])
@pytest.mark.parametrize("how", ["error_after_a_session_that_ran", "error_before_any_session"])
def test_a_stop_line_with_either_proof_taken_out_gives_no_once_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str, field: str
) -> None:
    runs, arm, _first = _stopped_in_an_ordinary_way(rig, how, monkeypatch)
    ledger = rig.root / "raw" / "ledger.jsonl"
    lines = [json.loads(x) for x in ledger.read_text().splitlines()]
    for line in lines:
        if line["kind"] == "stopped":
            assert field in line, "the row's premise: the stop says what was read and surveyed"
            del line[field]
    ledger.write_text(
        "".join(json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n" for x in lines)
    )
    _cleared_away(rig)
    once, other = _once_more(rig, runs)
    _refused_with_no_session(once, other, NOTHING_READ if field == "read" else NOT_SURVEYED)
    assert len(arm.calls) == 1
