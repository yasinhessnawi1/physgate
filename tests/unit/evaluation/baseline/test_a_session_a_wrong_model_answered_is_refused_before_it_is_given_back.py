"""A raw session another model than the pinned one answered is refused before it is given back.

A raw round gives a session back, and runs its entry again, where something of the machine's
ended it: the account's usage limit, a refused credential, or an API error met before an answer
existed, each by itself or by the time its wall clock came. Before it gives one back it asks which
models answered. Where one of them is not the pinned one, the round stops on the pair, exactly as
it does for such a session that ran to its end: the fault is the setup's, and the next session
may meet it too. A session a kill or a stop signal ended before its record was written is asked
the same of its stream at the next start; the rows that walk a round hold that.

Who answered is read as everywhere else. The client's own messages (``<synthetic>``) are no
model's, so a session they alone fill was answered by none and is given back as before. Every
other name counts, an empty one too, which is a wrong one wherever a session ran to its end.

The rows run on the stand-in store and the stand-in raw arm of the baseline's other rows. No
session is started.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import (
    RESET_EPOCH,
    StandInArm,
    StandInStore,
    copied,
    limit_lines,
    stand_in_store,
)
from test_a_raw_trial_is_run_once_more_only_as_a_new_round_of_its_one_entry import _round
from test_the_record_audit_re_derives_every_record_and_names_each_difference import _audit
from test_the_usage_limit_and_a_refused_credential_stop_the_round_and_spend_nothing import (
    AFTER,
    API_ERROR,
    BEFORE,
    _kinds,
    _ledger,
    _one,
    _refused,
    _start,
    _waits,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.record import BaselineRecord
from physgate.evaluation.baseline.runner import TRIALS

OTHER = "claude-other-1"
CLOCK = "wall_clock"
LIMIT = limit_lines(RESET_EPOCH)

#: Each way the machine ends a session the round gives back, as what the stand-in arm is told of
#: its first session, and the ledger line the round writes of it where the pinned model answered.
GIVEN_BACK: dict[str, tuple[dict[str, Any], str]] = {
    "the usage limit": ({"limited": {1: RESET_EPOCH}}, "limit"),
    "the usage limit at the clock": ({"stopped": {1: (CLOCK, LIMIT)}}, "limit"),
    "a refused credential": ({"refused": {1}}, "credential"),
    "an API error": ({"ended": {1: API_ERROR}}, "machine"),
}
ENDS = pytest.mark.parametrize("end", list(GIVEN_BACK))


def _message(model: str) -> dict[str, Any]:
    said = {"id": "m7", "role": "assistant", "model": model, "content": []}
    return {"type": "assistant", "message": said}


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("store"))


@pytest.fixture
def store(tmp_path: Path, made: StandInStore) -> StandInStore:
    return copied(made, tmp_path / "store")


def _is_refused(made: StandInStore, runs: Any, out: Path, arm: StandInArm) -> None:  # noqa: ANN401
    """The round stopped on the pair, on its first session, and says it as it always did."""
    refused = _refused(made, runs, out, arm, at=BEFORE)
    assert str(refused) == (
        "the raw arm differs from the harness run in more than the harness: answered_by"
    )
    assert refused.context == {
        "entry": "0",
        "refused_because": "pair_differs",
        "session_started": "true",
    }
    assert len(arm.calls) == 1 and not (out / TRIALS).exists()
    (stop,) = [line for line in _ledger(out) if line["kind"] == "stopped"]
    assert (stop["because"], stop["fields"]) == ("pair", ["answered_by"])
    assert not {"limit", "credential", "machine", "moving"} & set(_kinds(out))


@pytest.mark.parametrize("tier", ["visible", "held_out"])
@pytest.mark.parametrize("answer", [False, True], ids=["no answer", "an answer first"])
@ENDS
def test_a_wrong_model_is_refused_before_the_session_is_given_back(
    tmp_path: Path, store: StandInStore, end: str, answer: bool, tier: str
) -> None:
    arm = StandInArm(
        **GIVEN_BACK[end][0], answered={1: OTHER}, answered_first={1} if answer else set()
    )
    _is_refused(store, _one(tmp_path, store, tier), tmp_path / "round", arm)


def test_it_is_the_refusal_of_a_wrong_model_s_session_that_ran_to_its_end(
    tmp_path: Path, store: StandInStore
) -> None:
    arm = StandInArm(answered={1: OTHER})
    _is_refused(store, _one(tmp_path, store), tmp_path / "round", arm)


@ENDS
def test_a_wrong_model_beside_the_pinned_one_is_refused(
    tmp_path: Path, store: StandInStore, end: str
) -> None:
    arm = StandInArm(**GIVEN_BACK[end][0], notices={1: [_message(OTHER)]})
    _is_refused(store, _one(tmp_path, store), tmp_path / "round", arm)


@pytest.mark.parametrize("end", ["nothing", *GIVEN_BACK])
def test_an_empty_model_name_is_a_wrong_one_whatever_ended_the_session(
    tmp_path: Path, store: StandInStore, end: str
) -> None:
    how = {} if end == "nothing" else GIVEN_BACK[end][0]
    arm = StandInArm(**how, answered={1: ""})
    _is_refused(store, _one(tmp_path, store), tmp_path / "round", arm)


@pytest.mark.parametrize("who", ["the pinned model", "the client alone", "no message"])
@ENDS
def test_a_session_no_wrong_model_answered_is_given_back_as_before(
    tmp_path: Path, store: StandInStore, end: str, who: str
) -> None:
    how, kind = GIVEN_BACK[end]
    notices = {} if who == "no message" else {1: [_message("<synthetic>")]}
    arm = StandInArm(**how, notices=notices, unanswered=set() if who == "the pinned model" else {1})
    out, runs = tmp_path / "round", _one(tmp_path, store)
    if kind == "machine":
        _start(store, runs, out, arm, at=BEFORE)
    else:
        _waits(store, runs, out, arm, at=BEFORE)
        _start(store, runs, out, arm, at=AFTER, resume=True)
    assert _kinds(out) == ["round", "started", kind, "started", "moving", "recorded"]
    assert _audit(store, runs, out) == []


@ENDS
def test_a_session_a_kill_left_with_its_record_is_refused_by_the_next_start(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch, end: str
) -> None:
    class Killed(BaseException):
        pass

    def killed(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise Killed

    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(**GIVEN_BACK[end][0], answered={1: OTHER})
    with monkeypatch.context() as patched:
        patched.setattr(runner, "_after_session", killed)
        with pytest.raises(Killed):
            _start(store, runs, out, arm, at=BEFORE)
    refused = _refused(store, runs, out, arm, at=AFTER, resume=True)
    assert refused.context["refused_because"] == "pair_differs" and len(arm.calls) == 1


def test_the_stopped_entry_is_run_once_more_as_any_stopped_on_its_pair_and_never_in_its_round(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    _is_refused(store, runs, out, StandInArm(limited={1: RESET_EPOCH}, answered={1: OTHER}))
    again = StandInArm()
    refused = _refused(store, runs, out, again, at=AFTER, resume=True)
    assert refused.context["refused_because"] == "entry_stopped" and again.calls == []
    once_more = _round(store, runs, tmp_path / "again", StandInArm(), rerun_of=out)
    assert isinstance(once_more, BaselineRecord), once_more
    assert once_more.counts["visible"].passed == 1


# -- a round that was begun, or ended, before the rule ---------------------------------------------


@ENDS
def test_a_round_that_gave_such_a_session_back_before_the_rule_goes_on_and_audits_clean(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch, end: str
) -> None:
    """Its ledger says the session was given back, and that line is held to, not judged again."""

    class Killed(BaseException):
        pass

    proved = runner._proved_before

    def killed_at_the_second(trial: Any, held: Any, session: int) -> None:  # noqa: ANN401
        if session > 1:
            raise Killed
        proved(trial, held, session)

    how, kind = GIVEN_BACK[end]
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(**how, answered={1: OTHER})
    with monkeypatch.context() as patched:
        patched.setattr(runner, "_a_wrong_model_answered", lambda *_a: False)
        if kind == "machine":
            patched.setattr(runner, "_proved_before", killed_at_the_second)
            with pytest.raises(Killed):
                _start(store, runs, out, arm, at=BEFORE)
        else:
            _waits(store, runs, out, arm, at=BEFORE)
    assert _kinds(out) == ["round", "started", kind]
    record = _start(store, runs, out, arm, at=AFTER, resume=True)
    assert (record.counts["visible"].passed, len(arm.calls)) == (1, 2)
    assert _audit(store, runs, out) == []


def test_the_first_line_of_a_new_round_names_the_rules_it_named_before(
    tmp_path: Path, store: StandInStore
) -> None:
    """The rule needs no mark: it changes no trial a round records, only whether it goes on."""
    out = tmp_path / "round"
    record = _start(store, _one(tmp_path, store), out, StandInArm(), at=BEFORE)
    named = {k for k in _ledger(out)[0] if k.endswith("_at_the_clock")}
    assert named == {"usage_limit_at_the_clock", "machine_end_at_the_clock"}
    assert {k for k in record.pins if k.endswith("_at_the_clock")} == named
