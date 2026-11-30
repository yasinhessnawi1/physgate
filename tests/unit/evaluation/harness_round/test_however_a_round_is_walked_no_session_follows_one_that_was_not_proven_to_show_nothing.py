"""However a round is walked, no session follows one that was not proven to show nothing.

A seeded, random walk over the round rig (:mod:`round_walk`): sessions that end, show a canary,
halt, end on the machine, raise or are killed; a start killed at any of its writes, an append
that fails once, an error of the round's own steps; a person's removals between starts; a
held-out root away and back; a once more as a new round; a plain new round. After every step:

- no session of the pair follows another unless that one showed nothing and what it left was
  there to be read, whole, at a start with every held-out root in place (or it never ran);
- no session that showed a canary or halted is ever counted;
- a session that showed a canary and was settled with its stream there is stopped for it, and
  a start that says so has marked the version or said it could not.

How many seeds: ``PHYSGATE_WALK_SEEDS`` (120 where it is not set), each its own row so the
suite's workers share them. A seed that fails prints its steps: each one found is kept below as
a row of its own, by what it showed.
"""

from __future__ import annotations

import os

import pytest
from round_rig import Rig, make_rig
from round_walk import Walk, walked

from physgate.evaluation.baseline.record import BaselineRecord
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits
from physgate.evaluation.tiers.store import WORKING, role_root, work_root

SEEDS = int(os.environ.get("PHYSGATE_WALK_SEEDS", "120"))
STEPS = int(os.environ.get("PHYSGATE_WALK_STEPS", "12"))
FIRST = int(os.environ.get("PHYSGATE_WALK_FIRST", "0"))


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


@pytest.mark.parametrize("seed", range(FIRST, FIRST + SEEDS))
def test_a_walk_from_any_seed_keeps_the_three_rules_at_every_step(rig: Rig, seed: int) -> None:
    walk = walked(rig, seed, STEPS)
    assert walk.steps == STEPS


# ------------------------------------------------------------------ what the walk found, by name


def _why(found: object) -> object:
    return found.context.get("refused_because") if isinstance(found, BaselineError) else found


def _of_kind(walk: Walk, kind: str, out: str = "raw") -> list[dict[str, object]]:
    return [x for x in walk._ledger(out) if x.get("kind") == kind]


def _left_in_the_store(walk: Walk) -> list[str]:
    """What lies in the role's work root, and every record of work in its root."""
    works, root = work_root(walk.store, "control"), role_root(walk.store, "control")
    left = [p.name for p in works.iterdir()] if works.is_dir() else []
    return left + [p.name for p in root.iterdir() if p.name.endswith(WORKING)]


@pytest.mark.parametrize("kind", ["killed_after", "killed_after_canary"])
@pytest.mark.parametrize("removed", ["stream", "session", "trial"])
def test_a_killed_session_whose_stream_or_place_a_person_removed_is_never_run_again(
    rig: Rig, kind: str, removed: str
) -> None:
    walk = Walk(rig)
    walk.play([("start", {"plan": [kind]}), ("remove", {"what": removed})])
    again = walk.step("start")
    assert len(walk.sessions) == 1
    assert _why(again) == "trial_not_kept"
    # And for good: no later start, and no once more, gives the entry a session.
    later = walk.step("start")
    assert (_why(later), later.context["because"]) == ("entry_stopped", "trial_not_kept")
    assert "never run once more" in str(later)
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineError)
    assert len(walk.sessions) == 1


def test_a_note_of_an_unread_stream_that_cannot_be_written_refuses_the_start_by_name(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    first = walk.step("start", plan=["error_after_second_name_canary"], fail_kind="left_unread")
    assert _why(first) == "ledger_not_written"
    assert "nothing is removed" in str(first)
    # Nothing was named, and the way out a noted stream is given is not said over no note.
    assert not _of_kind(walk, "stopped") and not _of_kind(walk, "left_unread")
    assert "a person removes the trial" not in str(first)


def test_no_removal_after_a_note_that_could_not_be_written_gives_the_entry_a_second_session(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["error_after_second_name_canary"], fail_kind="left_unread")
    walk.step("start")
    walk.step("remove", what="trial")
    again = walk.step("start")
    assert len(walk.sessions) == 1
    assert _why(again) == "trial_not_kept"


def test_a_withheld_root_a_start_made_again_empty_is_not_one_an_owed_survey_was_taken_over(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    first = walk.step("start", plan=["error_after_planted_closed"])
    assert _why(first) == "error" and first.context["survey"] == "not_taken"
    walk.step("root_away", which=0)
    away = walk.step("start")
    assert _why(away) == "held_out_root_away"
    assert not _of_kind(walk, "left_surveyed")
    # Said by what is missing and by the way out: the root, and that a start made it again.
    assert walk.held_out[0] in str(away) and "put back" in str(away)
    # A second start with the root still away finds the one the first made, and is not fooled.
    assert _why(walk.step("start")) == "held_out_root_away"
    assert not _of_kind(walk, "left_surveyed")
    walk.step("root_back")
    back = walk.step("start")
    assert _why(back) == "withheld_halt"
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineError)
    assert len(walk.sessions) == 1


def test_an_arm_s_error_whose_stream_reads_again_is_named_the_error_it_was_never_a_kill(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    first = walk.step("start", plan=["error_after_closed"])
    assert _why(first) == "stream_unread"
    assert walk.step("heal")
    again = walk.step("start")
    # No session in the round after an arm's error: the stop is the error's, read and surveyed.
    assert len(walk.sessions) == 1
    assert _why(again) == "error"
    assert not _of_kind(walk, "killed")
    (stop,) = _of_kind(walk, "stopped")
    assert (stop["because"], stop["read"], stop["survey"]) == ("error", "stream", "clean")
    assert stop["error"] == "RawArmError"
    assert _why(walk.step("start")) == "entry_stopped"
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 2


@pytest.mark.parametrize("move", ["fails", "killed"])
def test_a_pair_s_stop_whose_move_did_not_end_is_moved_by_the_next_start_and_keeps_its_once_more(
    rig: Rig, move: str
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["clean"], pair=True, move=move)
    assert _left_in_the_store(walk)
    again = walk.step("start")
    assert _why(again) == "entry_stopped"
    # The trial lies where the round keeps it, its record of work gone, its check kept.
    assert _left_in_the_store(walk) == []
    (kept,) = _of_kind(walk, "left_surveyed")
    assert (kept["found"], kept["roots"], kept["after"]) == (0, "all_there", "move")
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 2


def test_an_error_between_a_session_s_line_and_the_arm_s_call_is_no_session_and_keeps_its_once_more(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    first = walk.step("start", error="cap")
    assert _why(first) == "error" and not walk.sessions
    (stop,) = _of_kind(walk, "stopped")
    assert (stop["read"], stop["survey"]) == ("no_session", "never_ran")
    assert "can no longer be read" not in str(first)
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 1


# ------------------------------------------------------------------ what is kept: one more each


@pytest.mark.parametrize(
    ("first", "ends"),
    [
        ("machine", BaselineRecord),
        ("killed_after", BaselineRecord),
        ("killed_before", BaselineRecord),
        ("signalled_after", BaselineRecord),
    ],
)
def test_a_session_the_machine_or_a_kill_ended_and_that_was_read_is_run_again_in_its_round(
    rig: Rig, first: str, ends: type
) -> None:
    walk = Walk(rig)
    found = walk.step("start", plan=[first, "clean"])
    if first != "machine":
        assert found == "killed"
        found = walk.step("start", plan=["clean"])
    assert isinstance(found, ends)
    assert [made.kind for made in walk.sessions] == [first, "clean"]


@pytest.mark.parametrize("first", ["limit", "credential"])
def test_a_session_a_wait_ended_and_that_was_read_is_run_again_once_the_wait_is_over(
    rig: Rig, first: str
) -> None:
    walk = Walk(rig)
    assert isinstance(walk.step("start", plan=[first]), RoundWaits)
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert [made.kind for made in walk.sessions] == [first, "clean"]


@pytest.mark.parametrize("place", ["visible", "protected"])
@pytest.mark.parametrize("first", ["error_before", "error_after", "untrusted"])
def test_a_stop_or_an_exclusion_over_a_session_that_was_read_keeps_its_once_more(
    rig: Rig, place: str, first: str
) -> None:
    walk = Walk(rig, place)
    walk.step("start", plan=[first])
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert [made.kind for made in walk.sessions][1:] == ["clean"]
    assert len(walk.sessions) == 2


def test_a_pair_that_differs_keeps_its_once_more(rig: Rig) -> None:
    walk = Walk(rig)
    assert _why(walk.step("start", plan=["clean"], pair=True)) == "pair_differs"
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 2


def test_a_recorded_trial_whose_harness_trial_was_run_once_more_keeps_its_once_more(
    rig: Rig,
) -> None:
    walk = Walk(rig, "replaced")
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 2
