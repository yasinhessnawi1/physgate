"""A raw session a kill left, answered by another model than the pinned one, stops its round.

A session a kill or a stop signal ended leaves no record. The next start reads its stream for a
held-out canary, surveys what it was withheld, and then asks which models answered it, as a
round asks of a session that ended. Where one of them is not the pinned one the round stops on
the pair, and the entry can be run once more only as a new round of its own.

The rows walk a round (:mod:`round_walk`), so the walk's own rules are asked after every step.
The next start is killed at each of its writes and at each step of the move, and however it is
killed the round ends the same way: one session, stopped on its pair, its trial moved and
cleared of its credential, the store left clean, and a once more that is given.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import round_walk
from round_rig import Killed, Rig, make_rig, setup_for
from round_walk import Walk

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.record import BaselineRecord
from physgate.evaluation.baseline.runner import BaselineError
from physgate.evaluation.tiers.store import WORKING, role_root, work_root
from physgate.orchestrator.credentials import Credential

OTHER = "claude-other-1"
SECRET = "not-a-token"
KILLED = "killed_after_other_model"
SIGNALLED = "signalled_after_other_model"
PLACES = pytest.mark.parametrize("place", ["visible", "protected"])
#: How many writes the next start makes until it has settled such a session.
WRITES = 4


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _stream(walk: Walk) -> Path:
    return walk.sessions[0].work / "session" / "stdout.jsonl"


def _pinned(walk: Walk) -> str:
    run = json.loads((Path(walk.runs.trials[0].run_dir) / "run.json").read_text())
    return str(run["models"]["roles"]["control"])


def _message(model: str) -> str:
    return json.dumps({"type": "assistant", "message": {"id": f"m-{model}", "model": model}})


def _stops(walk: Walk, out: str = "raw") -> list[dict[str, Any]]:
    return [x for x in walk._ledger(out) if x["kind"] == "stopped"]


#: What the stop's line says of such a session.
STOP = {
    "kind": "stopped",
    "index": 0,
    "session": 1,
    "because": "pair",
    "fields": ["answered_by"],
    "read": "stream",
    "survey": "clean",
}


def _is_the_pair_s(found: object, under: str | None = None) -> None:
    assert isinstance(found, BaselineError), found
    said = {"entry": "0", "refused_because": "pair_differs", "session_started": "true"}
    assert found.context == (said if under is None else {**said, "under": under})
    assert str(found) == (
        "the raw arm differs from the harness run in more than the harness: answered_by"
    )


def _left_in_the_store(walk: Walk) -> list[str]:
    works, root = work_root(walk.store, "control"), role_root(walk.store, "control")
    left = [p.name for p in works.iterdir()] if works.is_dir() else []
    return left + [p.name for p in root.iterdir() if p.name.endswith(WORKING)]


def _ends_on_its_pair(walk: Walk, said: dict[str, Any] = STOP) -> None:
    """However the round came here: stopped on the pair for good, and run once more by itself."""
    again = walk.step("start", plan=["clean"])
    assert isinstance(again, BaselineError), again
    assert again.context["refused_because"] == "entry_stopped"
    assert again.context["because"] == "pair"
    assert "only once more as a new round of its one entry" in str(again)
    assert len(walk.sessions) == 1
    (stop,) = _stops(walk)
    assert stop == said
    (killed,) = [x for x in walk._ledger("raw") if x["kind"] == "killed"]
    assert (killed["held_out_seen"], killed["read"], killed["survey"]) == (False, "stream", "clean")
    assert killed["left"]["place"] is True
    # Moved, cleared of its credential, with nothing left in the store that holds it closed.
    assert _left_in_the_store(walk) == []
    kept = walk._where(walk.sessions[0])
    assert kept is not None and kept != walk.sessions[0].work.parent
    assert not (kept / "place" / "session" / "config" / ".credentials.json").exists()
    # Its stream is kept where its credential could be scrubbed from it, and its line says so.
    kept_stream = (kept / "place" / "session" / "stdout.jsonl").exists()
    assert killed["left"].get("streams_removed", False) is not kept_stream
    for path in kept.rglob("*"):
        assert not path.is_file() or SECRET not in path.read_text(errors="replace"), path
    once = walk.step("once_more", out="once", plan=["clean"])
    assert isinstance(once, BaselineRecord), once
    assert [x.out for x in walk.sessions] == ["raw", "once"]


@PLACES
@pytest.mark.parametrize("kind", [KILLED, SIGNALLED])
def test_the_next_start_stops_on_the_pair_and_starts_no_session(
    rig: Rig, kind: str, place: str
) -> None:
    walk = Walk(rig, place)
    assert walk.step("start", plan=[kind]) == "killed"
    _is_the_pair_s(walk.step("start", plan=["clean"]))
    kinds = [x["kind"] for x in walk._ledger("raw")]
    # Read, then named, then said killed: the move comes after all three.
    at = kinds.index("left_read")
    assert kinds[at : at + 3] == ["left_read", "stopped", "killed"]
    _ends_on_its_pair(walk)


def test_a_killed_session_of_a_once_more_leaves_the_entry_stopped_twice(rig: Rig) -> None:
    walk = Walk(rig)
    walk.play(
        [
            ("start", {"plan": [KILLED]}),
            ("start", {}),
            ("once_more", {"out": "once", "plan": [KILLED]}),
        ]
    )
    found = walk.step("start", out="once")
    assert isinstance(found, BaselineError), found
    assert found.context["refused_because"] == "pair_differs"
    said = json.loads((rig.root / "once" / "round.json").read_text())
    assert said["status"] == runner.STOPPED_TWICE
    assert isinstance(walk.step("once_more", out="third", of="once"), BaselineError)
    assert len(walk.sessions) == 2


# -- what the stream holds -------------------------------------------------------------------------

#: What a stream may hold where the kill cut it, by the models of its messages; ``cut`` is a
#: last line that is not whole. And whether a wrong model answered it.
STREAMS: dict[str, tuple[Callable[[str], str], bool]] = {
    "a wrong model, then a cut line": (lambda _p: _message(OTHER) + "\n" + '{"type": "assi', True),
    "the pinned one, a wrong one, then a cut line": (
        lambda p: "\n".join([_message(p), _message(OTHER), _message(p)[:-9]]),
        True,
    ),
    "a wrong model on a whole last line with no line break": (lambda _p: _message(OTHER), True),
    "an empty model name": (lambda _p: _message("") + "\n", True),
    "the pinned one, then a wrong one's cut line": (
        lambda p: _message(p) + "\n" + _message(OTHER)[:-1],
        False,
    ),
    "a wrong one's cut line alone": (lambda _p: _message(OTHER)[:-2], False),
    "the pinned one": (lambda p: _message(p) + "\n", False),
    "the client alone": (lambda _p: _message("<synthetic>") + "\n", False),
    "nothing": (lambda _p: "", False),
}


@pytest.mark.parametrize("held", list(STREAMS))
def test_a_stream_cut_anywhere_counts_what_is_whole_and_a_cut_line_is_no_answer(
    rig: Rig, held: str
) -> None:
    text, wrong = STREAMS[held]
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    _stream(walk).write_text(text(_pinned(walk)))
    found = walk.step("start", plan=["clean"])
    if wrong:
        _is_the_pair_s(found)
        assert len(walk.sessions) == 1
        return
    assert isinstance(found, BaselineRecord), found
    assert _stops(walk) == [] and len(walk.sessions) == 2


# -- the checks before it keep their place ---------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "why"),
    [
        ("killed_after_other_model_canary", "held_out_seen"),
        ("killed_after_other_model_planted", "withheld_halt"),
    ],
)
def test_what_may_be_an_exposure_is_named_and_never_the_pair(rig: Rig, kind: str, why: str) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[kind])
    found = walk.step("start", plan=["clean"])
    assert isinstance(found, BaselineError) and found.context["refused_because"] == why
    assert [x["because"] for x in _stops(walk)] == [why]
    walk.step("remove", what="trial")
    assert isinstance(walk.step("once_more", out="once"), BaselineError)
    assert len(walk.sessions) == 1


def test_a_survey_that_cannot_be_taken_names_no_stop_and_the_next_start_names_it(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])

    def not_taken(*_a: object, **_k: object) -> bool:
        raise BaselineError("not taken", refused_because="left_survey_not_taken")

    with monkeypatch.context() as patched:
        patched.setattr(runner, "_left_halted", not_taken)
        found = walk.step("start", plan=["clean"])
    assert isinstance(found, BaselineError)
    assert found.context["refused_because"] == "left_survey_not_taken"
    assert _stops(walk) == [] and len(walk.sessions) == 1
    _is_the_pair_s(walk.step("start", plan=["clean"]))
    _ends_on_its_pair(walk)


# -- another credential in hand --------------------------------------------------------------------


def _replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    def setup(config: Any, role: Any) -> Any:  # noqa: ANN401
        return replace(setup_for(config, role), credential=Credential("subscription", "new-one"))

    monkeypatch.setattr(round_walk, "setup_for", setup)


def test_a_stream_that_is_removed_for_its_credential_is_asked_first(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    _replaced(monkeypatch)
    _is_the_pair_s(walk.step("start", plan=["clean"]))
    (killed,) = [x for x in walk._ledger("raw") if x["kind"] == "killed"]
    assert killed["left"]["streams_removed"] is True
    _ends_on_its_pair(walk)


def test_a_stream_an_earlier_start_read_and_removed_can_no_longer_be_asked(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    assert walk.step("start", kill_kind="stopped", after=False) == "killed"
    assert [x["kind"] for x in walk._ledger("raw")][-1] == "left_read"
    _stream(walk).unlink()
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert _stops(walk) == [] and len(walk.sessions) == 2


def test_a_session_an_earlier_start_said_killed_before_the_rule_is_not_asked_again(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    with monkeypatch.context() as patched:
        patched.setattr(runner, "_a_wrong_model_answered", lambda *_a: False)
        assert walk.step("start", kill_kind="started", after=False) == "killed"
    assert [x["kind"] for x in walk._ledger("raw")].count("killed") == 1
    assert isinstance(walk.step("start", plan=["clean"]), BaselineRecord)
    assert _stops(walk) == [] and len(walk.sessions) == 2


# -- a start that fails before it settles the session ----------------------------------------------

#: What the stop says where the next start failed before it came to settle the session.
UNDER = {**STOP, "error": "RuntimeError"}


@PLACES
@pytest.mark.parametrize("kind", [KILLED, SIGNALLED])
def test_a_start_that_fails_before_it_settles_the_session_still_asks_who_answered(
    rig: Rig, kind: str, place: str
) -> None:
    walk = Walk(rig, place)
    walk.step("start", plan=[kind])
    found = walk.step("start", error="setup")
    _is_the_pair_s(found, under="RuntimeError")
    # The error's own words may name the task: kept beside a visible trial's refusal alone.
    assert (found.__cause__ is not None) is (place == "visible")
    assert _stops(walk) == [UNDER]
    # It had no credential in hand to scrub the stream with: asked before it was removed.
    assert not _stream(walk).exists()
    _ends_on_its_pair(walk, UNDER)


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("line", ["stopped", "left_cleared", "killed"])
def test_such_a_start_or_the_one_after_it_may_be_killed_too(
    rig: Rig, line: str, after: bool
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    if line == "killed":
        walk.step("start", error="setup")
        assert walk.step("start", kill_kind=line, after=after) == "killed"
    else:
        assert walk.step("start", error="setup", kill_kind=line, after=after) == "killed"
    if not _stops(walk):
        _is_the_pair_s(walk.step("start", plan=["clean"]))
        _ends_on_its_pair(walk)
        return
    _ends_on_its_pair(walk, UNDER)


@pytest.mark.parametrize(
    ("kind", "why"),
    [
        ("killed_after_other_model_canary", "held_out_seen"),
        ("killed_after_other_model_planted", "withheld_halt"),
        ("killed_after", "error"),
    ],
)
def test_a_failing_start_names_an_exposure_first_and_the_error_where_no_wrong_model_answered(
    rig: Rig, kind: str, why: str
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[kind])
    found = walk.step("start", error="setup")
    assert isinstance(found, BaselineError) and found.context["refused_because"] == why
    assert [x["because"] for x in _stops(walk)] == [why]


def test_a_failing_start_that_cannot_survey_names_the_error_and_no_pair(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])

    def not_taken(*_a: object, **_k: object) -> bool:
        raise BaselineError("not taken", refused_because="left_survey_not_taken")

    with monkeypatch.context() as patched:
        patched.setattr(runner, "_left_halted", not_taken)
        found = walk.step("start", error="setup")
    assert isinstance(found, BaselineError) and found.context["refused_because"] == "error"
    (stop,) = _stops(walk)
    assert (stop["because"], stop["survey"]) == ("error", "not_taken")


def test_a_session_the_arm_raised_over_stands_under_its_error(rig: Rig) -> None:
    walk = Walk(rig)
    found = walk.step("start", plan=["error_after_other_model"])
    assert isinstance(found, BaselineError)
    assert found.context["refused_because"] == "error"
    assert [x["because"] for x in _stops(walk)] == ["error"]


@pytest.mark.parametrize("error", [None, "setup"])
def test_one_the_arm_raised_over_in_an_earlier_start_stands_under_its_error_too(
    rig: Rig, error: str | None
) -> None:
    walk = Walk(rig)
    found = walk.step("start", plan=["error_after_closed_other_model"])
    assert isinstance(found, BaselineError)
    assert found.context["refused_because"] == "stream_unread"
    _stream(walk).chmod(0o600)
    walk.step("start", error=error)
    assert [x["because"] for x in _stops(walk)] == ["error"]


def test_messages_that_cannot_be_read_stop_the_entry_on_the_error(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    message = {"id": "m", "model": OTHER, "usage": 7}
    _stream(walk).write_text(json.dumps({"type": "assistant", "message": message}) + "\n")
    found = walk.step("start", plan=["clean"])
    assert isinstance(found, BaselineError) and found.context["refused_because"] == "error"
    (stop,) = _stops(walk)
    assert (stop["because"], stop["error"]) == ("error", "TypeError")
    assert len(walk.sessions) == 1


# -- a kill at every step --------------------------------------------------------------------------


def test_the_next_start_makes_as_many_writes_as_the_rows_below_kill_it_at(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    before = len(walk._ledger("raw"))
    _is_the_pair_s(walk.step("start", kill_at=WRITES + 1))
    assert len(walk._ledger("raw")) - before == WRITES


@pytest.mark.parametrize(
    ("place", "credential"),
    [("visible", "the same"), ("visible", "another"), ("protected", "the same")],
)
@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("at", range(1, WRITES + 1))
def test_a_start_killed_at_any_of_its_writes_ends_the_same(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, at: int, after: bool, credential: str, place: str
) -> None:
    walk = Walk(rig, place)
    walk.step("start", plan=[KILLED])
    if credential == "another":
        _replaced(monkeypatch)
    if walk.step("start", kill_at=at, after=after) != "killed":
        pytest.fail("the start made fewer writes than this row kills it at")
    if not _stops(walk):
        _is_the_pair_s(walk.step("start", plan=["clean"]))
    _ends_on_its_pair(walk)


#: The steps of the move and of the check after it, in no ledger line's write.
STEPS = ("_move_or_stop", "_finish", "_checked_then", "_withheld_clean", "_keep_the_check")


def _killed_at(monkeypatch: pytest.MonkeyPatch, step: str, after: bool) -> None:
    real = getattr(runner, step)

    def killed(*a: Any, **k: Any) -> None:  # noqa: ANN401
        if after:
            real(*a, **k)
        raise Killed

    monkeypatch.setattr(runner, step, killed)


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize(
    ("step", "place"), [*((step, "visible") for step in STEPS), ("_finish", "protected")]
)
def test_a_start_killed_at_any_step_of_the_move_ends_the_same(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, step: str, after: bool, place: str
) -> None:
    walk = Walk(rig, place)
    walk.step("start", plan=[KILLED])
    with monkeypatch.context() as patched:
        _killed_at(patched, step, after)
        assert walk.step("start") == "killed"
    _ends_on_its_pair(walk)


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("step", ["_say_killed", *STEPS])
def test_the_start_that_finishes_the_stop_may_be_killed_too(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, step: str, after: bool
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    assert walk.step("start", kill_kind="stopped", after=True) == "killed"
    with monkeypatch.context() as patched:
        _killed_at(patched, step, after)
        assert walk.step("start") == "killed"
    _ends_on_its_pair(walk)


def test_a_move_that_fails_is_made_again_by_the_next_start(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    found = walk.step("start", move="fails")
    assert isinstance(found, BaselineError) and found.context["refused_because"] == "move"
    _ends_on_its_pair(walk)


def test_a_session_that_is_not_cleared_of_its_credential_is_not_moved(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    assert walk.step("start", kill_kind="stopped", after=True) == "killed"
    with monkeypatch.context() as patched:
        patched.setattr(runner, "_clear_what_stops_left", lambda *_a: None)
        found = walk.step("start")
    assert isinstance(found, BaselineError)
    assert found.context["refused_because"] == "left_session_not_cleared"
    assert walk.sessions[0].work.is_dir() and _stream(walk).exists()
    _ends_on_its_pair(walk)


def test_a_trial_a_person_took_out_after_its_stop_is_still_given_its_once_more(rig: Rig) -> None:
    walk = Walk(rig)
    walk.step("start", plan=[KILLED])
    assert walk.step("start", kill_kind="stopped", after=True) == "killed"
    walk.step("remove", what="trial")
    again = walk.step("start")
    assert isinstance(again, BaselineError)
    assert again.context["refused_because"] == "entry_stopped"
    # Read and surveyed before the stop was named: nothing is left for a resume to finish.
    assert "once the cause" not in str(again) and "only once a resume" not in str(again)
    assert isinstance(walk.step("once_more", out="once", plan=["clean"]), BaselineRecord)


@PLACES
def test_the_pair_is_settled_with_a_verdict_and_never_stalled(rig: Rig, place: str) -> None:
    walk = Walk(rig, place)
    walk.step("start", plan=["machine", KILLED])
    walk.settle()
    assert walk.verdicts() and not walk.excuses
