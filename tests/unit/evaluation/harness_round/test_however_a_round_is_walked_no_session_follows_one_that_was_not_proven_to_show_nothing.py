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

import json
import os

import pytest
from round_rig import Rig, make_rig
from round_walk import Walk, walked
from walk_weakenings import KEPT_SEEDS

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.record import BaselineRecord
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits
from physgate.evaluation.tiers.store import WORKING, role_root, work_root

SEEDS = int(os.environ.get("PHYSGATE_WALK_SEEDS", "120"))
STEPS = int(os.environ.get("PHYSGATE_WALK_STEPS", "12"))
FIRST = int(os.environ.get("PHYSGATE_WALK_FIRST", "0"))


def _seeds() -> list[int]:
    """The seeds this run walks: a list where one is named, else the range and the kept seeds."""
    named = os.environ.get("PHYSGATE_WALK_SEEDLIST")
    if named is not None:
        return [int(seed) for seed in named.split(",") if seed]
    walked_always = set(KEPT_SEEDS) if "PHYSGATE_WALK_SEEDS" not in os.environ else set()
    return sorted(set(range(FIRST, FIRST + SEEDS)) | walked_always)


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


@pytest.mark.parametrize("seed", _seeds())
def test_a_walk_from_any_seed_keeps_the_three_rules_at_every_step(rig: Rig, seed: int) -> None:
    walk = walked(rig, seed, STEPS)
    assert walk.walked == STEPS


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


@pytest.mark.parametrize("what", ["read", "survey"])
def test_a_once_more_whose_first_session_never_left_its_hold_asks_the_earlier_proof_again(
    rig: Rig, what: str
) -> None:
    # Killed once its first session's line was written, before the session left its hold: the
    # session never ran, so the next follows the earlier round's session, and the door asks
    # that round's ledger again; a proof gone from it since the link refuses the session.
    walk = Walk(rig)
    walk.play(
        [
            ("start", {"plan": ["error_after"]}),
            (
                "once_more",
                {
                    "out": "once",
                    "plan": ["clean"],
                    "taken_out": True,
                    "kill_kind": "started",
                    "after": True,
                },
            ),
            ("strip_proof", {"what": what, "out": "raw"}),
        ]
    )
    again = walk.step("start", out="once", plan=["clean"])
    assert isinstance(again, BaselineError)
    assert _why(again) == ("nothing_read" if what == "read" else "left_survey_not_taken")
    assert len(walk.sessions) == 1


def test_the_walk_excuses_a_pair_for_what_came_to_it_alone_and_settles_the_other(
    rig: Rig,
) -> None:
    # A session that left what can never be read excuses its own pair from a verdict, never
    # the other: the other is settled and must reach one.
    walk = Walk(rig, "two")
    walk.step("start", plan=["error_after_stream_gone"])
    walk.settle()
    assert walk.verdict(1)
    assert sorted(walk.excuses) == [0]


def test_a_stop_in_a_once_more_that_only_a_kill_touched_is_not_excused(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["error_after"])
    killed = walk.step(
        "once_more", out="once", plan=["clean"], taken_out=True, kill_kind="started", after=False
    )
    assert killed == "killed"
    # Were a regression to stop the entry after a mere kill, the walk must not excuse it.
    ledger = rig.root / "once" / "ledger.jsonl"
    stop = {"because": "error", "index": 0, "kind": "stopped", "session": 1}
    ledger.write_text(ledger.read_text() + json.dumps(stop) + "\n")
    assert walk._stopped_in_a_once_more() == []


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


@pytest.mark.parametrize("showed", ["canary", "halt"])
def test_a_stop_s_line_that_cannot_be_written_still_names_what_the_session_showed(
    rig: Rig, showed: str
) -> None:
    walk = Walk(rig)
    # The stop's own line fails once. The start goes no further, and names no error: but a
    # canary's stop, or a halt's, is not left to a later start for that.
    first = walk.step("start", plan=[showed], fail_kind="stopped")
    assert _why(first) == ("held_out_seen" if showed == "canary" else "withheld_halt")
    assert [x["because"] for x in _of_kind(walk, "stopped")][:1] == [_why(first)]


def test_a_line_that_cannot_be_written_over_a_session_that_showed_nothing_names_no_stop(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    first = walk.step("start", plan=["clean"], fail_kind="moving")
    assert _why(first) == "ledger_not_written" and first.context["line"] == "moving"
    assert not _of_kind(walk, "stopped")
    # Resumed, the session is finished from its files: recorded, and never run again.
    assert isinstance(walk.step("start"), BaselineRecord)
    assert len(walk.sessions) == 1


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


def test_the_survey_itself_takes_none_over_a_withheld_root_a_start_made_again_empty(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # With the round's own refusal at its start taken away, the survey still knows.
    monkeypatch.setattr(runner, "_require_roots_there", lambda _runs, _roots: None)
    walk = Walk(rig)
    walk.asks_the_start_s_refusal = False
    walk.step("start", plan=["error_after_planted_closed"])
    walk.step("root_away", which=0)
    away = walk.step("start")
    assert _why(away) == "left_survey_not_taken"
    assert walk.held_out[0] in str(away) and "put back" in str(away)
    # And at the next start, when the empty root is one an earlier start made.
    assert _why(walk.step("start")) == "left_survey_not_taken"
    assert not _of_kind(walk, "left_surveyed")


@pytest.mark.parametrize("which", [0, 2, 3])
def test_a_round_is_refused_at_its_start_while_a_held_out_root_is_away_and_says_the_way_out(
    rig: Rig, which: int
) -> None:
    walk = Walk(rig)
    walk.step("root_away", which=which)
    away = walk.step("start", plan=["clean"])
    assert _why(away) == "held_out_root_away"
    assert walk.held_out[which] in str(away) and "put back" in str(away)
    assert "and the round is resumed" in str(away)
    assert not walk.sessions and not (rig.root / "raw").exists()
    walk.step("root_back")
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)


def test_a_work_root_a_resume_made_again_is_no_root_the_round_goes_on_over(rig: Rig) -> None:
    walk = Walk(rig)
    # The machine's end is named and the round killed before its trial's move: the trial
    # lies in the work root, which is then moved aside. The resume makes an empty one.
    walk.step("start", plan=["machine"], kill_kind="machine", after=1)
    walk.step("root_away", which=1)
    away = walk.step("start", plan=["clean"])
    assert _why(away) == "held_out_root_away" and walk.held_out[1] in str(away)
    assert len(walk.sessions) == 1
    walk.step("root_back")
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert len(walk.sessions) == 2


@pytest.mark.parametrize("first", ["machine", "killed_after"])
def test_a_round_is_not_resumed_while_a_held_out_root_is_away_and_goes_on_once_it_is_back(
    rig: Rig, first: str
) -> None:
    walk = Walk(rig)
    # Killed in its session, or once the machine's end was named and before its trial's move.
    walk.step("start", plan=[first], kill_kind="machine" if first == "machine" else None, after=1)
    walk.step("root_away", which=3)
    away = walk.step("start")
    assert _why(away) == "held_out_root_away" and len(walk.sessions) == 1
    walk.step("root_back")
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)


def test_a_session_whose_process_facts_are_gone_is_surveyed_all_the_same_under_an_error(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    walk.play([("start", {"plan": ["killed_after_planted"]}), ("remove", {"what": "facts"})])
    # A start that raises before it comes to the entry: the session ran, by its stream and by
    # the ledger, and what it left beneath a held-out root is found.
    again = walk.step("start", error="setup")
    assert _why(again) == "withheld_halt"
    assert "the withheld-file survey the round took" in str(again)
    assert "sentinel halted" not in str(again)
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineError)
    assert len(walk.sessions) == 1


def test_a_stream_that_holds_anything_is_a_session_that_ran_whatever_else_is_gone(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    walk.play([("start", {"plan": ["killed_after_planted"]}), ("remove", {"what": "facts"})])
    # Neither its process facts nor the ledger's own line: the stream alone says it ran.
    assert walk.step("strip", kind="released")
    again = walk.step("start", error="setup")
    assert _why(again) == "withheld_halt"
    assert len(walk.sessions) == 1


def test_a_killed_session_s_line_that_does_not_say_what_was_read_gives_the_entry_no_session(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["killed_after"])
    # The resume reads the session and is killed once its line is written; the line is then
    # as a writer that kept no proof would have left it.
    assert walk.step("start", kill_kind="killed", after=1) == "killed"
    assert walk.step("strip", kind="killed", field="read")
    again = walk.step("start", plan=["clean"])
    assert _why(again) == "record_unread" and again.context["entry"] == "0"
    assert "earlier_round" not in again.context
    assert len(walk.sessions) == 1 and len(_of_kind(walk, "started")) == 1


def test_a_once_more_is_asked_for_its_proof_again_where_its_session_starts(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["error_after"])
    walk.step("remove", what="trial")
    # The link is made on the proof, and the new round killed before its session's line.
    assert walk.step("once_more", out="once", plan=["clean"], kill_kind="started") == "killed"
    assert not walk.sessions[1:]
    # The earlier round's stop then says nothing of what was read.
    assert walk.step("strip", kind="stopped", field="read")
    again = walk.step("start", out="once", plan=["clean"])
    assert _why(again) == "nothing_read" and again.context.get("earlier_round")
    assert len(walk.sessions) == 1 and not _of_kind(walk, "started", "once")


def test_a_stream_noted_unread_that_is_gone_is_never_run_again_whatever_else_is_gone(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    # The arm raises over a stream that never reads; the ledger notes it. Then everything
    # else that says the session ran goes (its process facts, the ledger's own line), and
    # the stream itself: the note alone still keeps the entry from a second session.
    assert _why(walk.step("start", plan=["error_after_second_name"])) == "stream_unread"
    notes = [(x["what"], x.get("under"), x.get("error")) for x in _of_kind(walk, "left_unread")]
    assert notes == [("stream", "arm", "RawArmError")]
    walk.step("remove", what="facts")
    assert walk.step("strip", kind="released")
    walk.step("remove", what="stream")
    assert _why(walk.step("start", plan=["clean"])) == "trial_not_kept"
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineError)
    assert len(walk.sessions) == 1


def test_a_record_noted_unread_under_an_error_and_then_removed_is_never_run_again(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    # The session ended and left a record that cannot be read; the arm raised. A person
    # removes the record at once: its stream is there and clean, and is not read in its place.
    assert _why(walk.step("start", plan=["error_record_cut"])) == "record_unread"
    assert [x["what"] for x in _of_kind(walk, "left_unread")] == ["record"]
    walk.step("remove", what="record")
    assert _why(walk.step("start", plan=["clean"])) == "trial_not_kept"
    assert len(walk.sessions) == 1


def test_a_stream_a_start_read_and_said_so_is_read_though_it_is_gone_at_the_next(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["killed_after"])
    # The resume reads the stream, says so, and is killed before the session's own line;
    # the stream goes (a start that could not scrub another credential from it removes it).
    assert walk.step("start", kill_kind="left_read", after=1) == "killed"
    (read,) = _of_kind(walk, "left_read")
    assert read["session"] == 1
    for made in walk.sessions:
        (made.work / "session" / "stdout.jsonl").unlink()
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert len(walk.sessions) == 2


def test_a_check_that_kept_nothing_is_made_again_before_the_session_that_waits_for_it(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    # The machine ends the first session, and the check after its move is made with a root
    # away for that moment: nothing is kept. The door makes it again and then asks.
    found = walk.step("start", plan=["machine", "clean"], check_away=True)
    assert isinstance(found, BaselineRecord) and len(walk.sessions) == 2
    kept = [x["session"] for x in _of_kind(walk, "left_surveyed")]
    assert kept == [1, 2]


def test_a_recorded_trial_whose_check_kept_nothing_is_not_run_once_more(rig: Rig) -> None:
    walk = Walk(rig)
    assert isinstance(walk.step("start", plan=["untrusted"], check_away=True), BaselineRecord)
    assert not _of_kind(walk, "left_surveyed")
    once = walk.step("once_more", out="once")
    assert _why(once) == "left_survey_not_taken" and len(walk.sessions) == 1
    assert "keeps the record it has" in str(once)


def test_a_stream_with_no_process_facts_beside_it_is_no_session_that_never_ran(rig: Rig) -> None:
    walk = Walk(rig)
    walk.play([("start", {"plan": ["killed_after"]}), ("remove", {"what": "facts"})])
    walk.step("start", error="setup")
    (stop,) = _of_kind(walk, "stopped")
    assert (stop["because"], stop["read"], stop["survey"]) == ("error", "stream", "clean")


def test_the_proof_is_the_last_session_s_own_never_an_earlier_session_s_of_the_entry(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    # A first session a kill left, read and surveyed; a second whose stream was gone when the
    # arm raised: what the ledger proves of the first proves nothing of the second.
    walk.step("start", plan=["killed_after"])
    second = walk.step("start", plan=["error_after_stream_gone"])
    assert _why(second) == "error"
    (killed,) = _of_kind(walk, "killed")
    assert (killed["session"], killed["read"], killed["survey"]) == (1, "stream", "clean")
    (stop,) = _of_kind(walk, "stopped")
    assert (stop["session"], stop["read"]) == (2, "stream_gone")
    walk.step("remove", what="trial")
    once = walk.step("once_more", out="once")
    assert _why(once) == "stream_unread"
    assert len(walk.sessions) == 2


def test_the_kept_check_is_the_last_session_s_own_never_an_earlier_session_s(rig: Rig) -> None:
    walk = Walk(rig)
    # The machine ends the first session: its trial is moved and its check kept. The second
    # differs from its pair and its move fails: no check after its move is ever kept.
    walk.step("start", plan=["machine", "clean"], pair=True, move="fails", move_at=2)
    (kept,) = _of_kind(walk, "left_surveyed")
    assert kept["session"] == 1
    walk.step("remove", what="trial")
    once = walk.step("once_more", out="once")
    assert _why(once) == "left_survey_not_taken"
    assert "check after its trial's move" in str(once)
    assert len(walk.sessions) == 2


def test_a_machine_end_then_an_error_is_run_once_more_on_the_second_session_s_proof(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    assert _why(walk.step("start", plan=["machine", "error_after"])) == "error"
    (stop,) = _of_kind(walk, "stopped")
    assert (stop["session"], stop["read"], stop["survey"]) == (2, "stream", "clean")
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 3


# ------------------------------------------------------------------ what is kept: one more each


def test_a_stream_read_where_the_error_came_and_a_survey_taken_at_a_later_start_are_one_proof(
    rig: Rig,
) -> None:
    # Found by the walk (seed 660), against its own account, which asked for both at one
    # start. The stream is read whole where the arm raised, with a root that could not be
    # listed then; a person removes the stream; the resume takes the survey around the trial,
    # every root in place. Each is kept on the ledger, and together they free the once more.
    walk = Walk(rig)
    first = walk.step("start", plan=["error_after_root_closed"])
    assert _why(first) == "error" and first.context["survey"] == "not_taken"
    (stop,) = _of_kind(walk, "stopped")
    assert (stop["read"], stop["survey"]) == ("stream", "not_taken")
    walk.step("remove", what="stream")
    assert _why(walk.step("start")) == "entry_stopped"
    (kept,) = _of_kind(walk, "left_surveyed")
    assert (kept["found"], kept["roots"]) == (0, "all_there")
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineRecord)
    assert len(walk.sessions) == 2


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


# ------------------------------------------------- a resume cut short, a place made again


@pytest.mark.parametrize("kind", ["killed_after_planted", "killed_after"])
@pytest.mark.parametrize("removed", ["trial", "session"])
@pytest.mark.parametrize("cut", [("left_read", 1), ("killed", 0)])
def test_a_resume_killed_once_it_said_the_stream_was_read_never_says_a_survey_it_did_not_take(
    rig: Rig, kind: str, removed: str, cut: tuple[str, int]
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[kind])
    # The resume reads the stream, says so, and is killed before the session's own line.
    assert walk.step("start", kill_kind=cut[0], after=cut[1]) == "killed"
    assert _of_kind(walk, "left_read") and not _of_kind(walk, "killed")
    walk.step("remove", what=removed)
    again = walk.step("start", plan=["clean"])
    # No survey can be taken around a place that is gone: no line says one was, and no
    # session is run on it. A name the session left was found by the cut resume's own
    # survey, and where its stop was written before the kill the entry stands under it.
    halted = [x["because"] for x in _of_kind(walk, "stopped")][:1] == ["withheld_halt"]
    assert _why(again) == ("entry_stopped" if halted else "trial_not_kept")
    assert not _of_kind(walk, "killed") and len(walk.sessions) == 1


def test_a_stream_gone_between_a_resume_s_two_looks_at_it_was_not_read(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["killed_after"])
    monkeypatch.setattr(runner, "_what_the_stream_shows", lambda *_a, **_k: runner.STREAM_GONE)
    again = walk.step("start", plan=["clean"])
    assert _why(again) == "trial_not_kept"
    assert not _of_kind(walk, "left_read") and len(walk.sessions) == 1


def test_a_count_a_survey_kept_is_never_made_clean_by_a_line_written_after_it(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["killed_after"])
    assert walk.step("start", kill_kind="started") == "killed"
    # A count above nothing, as an earlier start's survey kept it, before the session's line.
    path = rig.root / "raw" / "ledger.jsonl"
    lines = path.read_text().splitlines()
    at = next(i for i, x in enumerate(lines) if '"kind":"killed"' in x)
    found = '{"found":1,"index":0,"kind":"left_surveyed","session":1}'
    path.write_text("\n".join([*lines[:at], found, *lines[at:]]) + "\n")
    again = walk.step("start", plan=["clean"])
    assert _why(again) == "rerun_refused" and len(walk.sessions) == 1


@pytest.mark.parametrize("first", ["killed_after", "machine"])
def test_a_work_root_set_aside_and_resumed_twice_stops_no_entry_and_runs_no_session(
    rig: Rig, first: str
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[first], kill_kind="machine" if first == "machine" else None, after=1)
    walk.step("root_away", which=1)
    for _ in range(3):
        # The first resume makes an empty work root; the later ones find it and know it.
        away = walk.step("start", plan=["clean"])
        assert _why(away) == "held_out_root_away" and walk.held_out[1] in str(away)
        assert "put back" in str(away)
    assert len(walk.sessions) == 1 and not _of_kind(walk, "stopped")
    assert [x["session"] for x in _of_kind(walk, "left_surveyed")] == []
    walk.step("root_back")
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert [made.kind for made in walk.sessions] == [first, "clean"]


@pytest.mark.parametrize("first", ["killed_after", "machine"])
def test_a_work_root_a_person_made_again_empty_stops_no_entry_and_runs_no_session(
    rig: Rig, first: str
) -> None:
    # Made again by a person, not by a start: no start knows it for one it made, so only the
    # directory its sessions' lines name tells it from the work root the trial lies in.
    walk = Walk(rig)
    walk.step("start", plan=[first], kill_kind="machine" if first == "machine" else None, after=1)
    walk.step("root_away", which=1)
    os.mkdir(walk.held_out[1], 0o700)
    for _ in range(2):
        away = walk.step("start", plan=["clean"])
        assert _why(away) == "held_out_root_away" and walk.held_out[1] in str(away)
    assert len(walk.sessions) == 1 and not _of_kind(walk, "stopped")
    walk.step("root_back")
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert [made.kind for made in walk.sessions] == [first, "clean"]


def _kept_files(walk: Walk, number: int) -> list[str]:
    from physgate.evaluation.tiers.store import withheld_root

    made = walk.sessions[number - 1]
    held = withheld_root(walk.store, "control") / "baseline" / made.round_id / made.name
    kept = held if walk.place == "protected" else walk.rig.root / made.out / "work" / made.name
    return sorted(str(x.relative_to(kept)) for x in kept.rglob("*") if x.is_file())


def _a_place_made_again(walk: Walk, number: int) -> None:
    """What a process a session left running makes by a full path once its trial was moved."""
    stray = walk.sessions[number - 1].work / "session" / "config"
    stray.mkdir(parents=True)
    (stray / "left-by-a-survivor").write_text("x")


@pytest.mark.parametrize("place", ["visible", "protected", "replaced"])
@pytest.mark.parametrize(
    "case", ["killed_and_cut_before_the_next_session", "scored_and_cut_before_its_record", "later"]
)
def test_a_place_made_again_after_its_trial_was_moved_is_refused_and_the_kept_trial_untouched(
    rig: Rig, place: str, case: str
) -> None:
    walk = Walk(rig, place)
    if case == "killed_and_cut_before_the_next_session":
        walk.step("start", plan=["killed_after"])
        assert walk.step("start", kill_kind="started") == "killed"
    elif case == "scored_and_cut_before_its_record":
        assert walk.step("start", plan=["clean"], kill_kind="recorded") == "killed"
    else:
        walk.step("start", plan=["machine", "killed_after"])
        assert walk.step("start", kill_kind="started") == "killed"
    before = _kept_files(walk, 1)
    assert before
    _a_place_made_again(walk, 1)
    started = len(walk.sessions)
    for _ in range(2):
        again = walk.step("start", plan=["clean"])
        assert _why(again) == "stray_place", again
        # Said by its name and by what was found in it; nothing removed, nothing moved in.
        assert walk.sessions[0].work.parent.name in str(again)
        assert "place/session/config/left-by-a-survivor" in str(again)
        assert _kept_files(walk, 1) == before
        assert (walk.sessions[0].work / "session" / "config" / "left-by-a-survivor").exists()
        assert len(walk.sessions) == started
    # A person removes it, and the round goes on from where it stood.
    import shutil

    shutil.rmtree(walk.sessions[0].work.parent)
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert _kept_files(walk, 1) == before


def test_a_protected_trial_in_both_places_is_refused_at_its_move_as_at_the_resume_s_first_look(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A rename leaves a protected trial in one place or the other. With the resume's first
    # look at the work root taken away, the move made again still refuses a place made again
    # where the trial was moved from, and moves nothing over the kept trial.
    walk = Walk(rig, "protected")
    # Scored and moved, and killed before its record: the resume makes the move again.
    assert walk.step("start", plan=["clean"], kill_kind="recorded") == "killed"
    before = _kept_files(walk, 1)
    _a_place_made_again(walk, 1)
    monkeypatch.setattr(runner, "_require_no_stray_place", lambda *a, **k: None)
    again = walk.step("start", plan=["clean"])
    assert _why(again) == "stray_place", again
    assert _kept_files(walk, 1) == before
    assert (walk.sessions[0].work / "session" / "config" / "left-by-a-survivor").exists()


def test_a_place_named_for_a_session_the_ledger_never_started_is_refused_and_left(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=["killed_after"])
    # Named for the entry's third session, while the ledger started only its first.
    name = walk.sessions[0].work.parent.name
    stray = walk.sessions[0].work.parent.with_name(name[: -len("-1")] + "-3")
    (stray / "made").mkdir(parents=True)
    (stray / "made" / "by-someone").write_text("x")
    for _ in range(2):
        again = walk.step("start", plan=["clean"])
        assert _why(again) == "stray_place", again
        assert stray.name in str(again) and "never" not in stray.name
        assert (stray / "made" / "by-someone").exists()
        assert len(walk.sessions) == 1


def test_an_error_s_owed_survey_whose_trial_is_gone_is_said_gone_for_good_at_every_resume(
    rig: Rig,
) -> None:
    walk = Walk(rig)
    first = walk.step("start", plan=["error_after_root_closed"])
    assert _why(first) == "error" and first.context["survey"] == "not_taken"
    walk.step("remove", what="trial")
    for _ in range(2):
        again = walk.step("start")
        assert _why(again) == "entry_stopped"
        assert "can no longer be" in str(again) and "never run once more" in str(again)
    assert _why(walk.step("once_more", out="once")) == "left_survey_not_taken"
    assert len(walk.sessions) == 1


def test_a_check_made_again_that_the_store_refuses_says_so_where_the_door_refuses(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    # The machine ends the first session, and the check after its move keeps nothing (a
    # root away for that moment). The door makes the check again with every root in place,
    # and by then the store does not read clean.
    real, calls = runner._withheld_clean, [0]

    def unclean_the_second_time(trial: object, held: object) -> None:
        calls[0] += 1
        if calls[0] > 1:
            raise BaselineError("the store holds an entry", refused_because="withheld_file_unsure")
        real(trial, held)  # type: ignore[arg-type]

    monkeypatch.setattr(runner, "_withheld_clean", unclean_the_second_time)
    again = walk.step("start", plan=["machine", "clean"], check_away=True)
    assert _why(again) == "left_survey_not_taken", again
    assert again.context.get("check") == "withheld_file_unsure"
    assert "with every held-out root in place, and it refused" in str(again)
    assert len(walk.sessions) == 1


def test_a_round_of_two_entries_gives_each_pair_its_own_sessions(rig: Rig) -> None:
    walk = Walk(rig, "two")
    assert len(walk.runs.trials) == 2
    found = walk.step("start", plan=["machine", "clean", "killed_after"])
    assert found == "killed"
    assert [(x.index, x.number, x.kind) for x in walk.sessions] == [
        (0, 1, "machine"),
        (0, 2, "clean"),
        (1, 1, "killed_after"),
    ]
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert [(x.pair, x.number) for x in walk.sessions][-1] == (1, 2)
