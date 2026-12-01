"""An entry stopped in its once more is said to be stopped twice and not run, never only missing.

A once more is an entry's second run and its last: an entry stopped in its round, then stopped
again in the once more, is never run a third time, and the cell has no raw record of its trial.
That is right, and it must be said where the round is read: every start of the once more prints
how many of its entries stand so (``stopped_twice``) and that they are not run, and the round's
own ``round.json`` says the same, with the earlier round and how its entry ended. A round that
is no once more, or whose entry stands under no stop, says nothing of the kind.
"""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path

import pytest
from round_rig import Rig, make_rig
from round_walk import Walk

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.cli import refused_line
from physgate.evaluation.baseline.runner import ROUND_RECORD, BaselineError


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return make_rig(tmp_path_factory.mktemp("rig"))


def _stopped_twice(rig: Rig) -> Walk:
    walk = Walk(rig)
    # The entry stops on an error in its round; a person takes its trial out, as the refusal
    # asks, and the once more stops on an error too.
    walk.play(
        [
            ("start", {"plan": ["error_after"]}),
            ("once_more", {"out": "once", "plan": ["error_after"], "taken_out": True}),
        ]
    )
    return walk


def test_the_second_stop_s_own_refusal_says_stopped_twice_and_not_run(rig: Rig) -> None:
    walk = _stopped_twice(rig)
    stopped = walk.outcomes[-1]
    assert isinstance(stopped, BaselineError)
    assert stopped.context["refused_because"] == "error"
    assert (stopped.context.get("stopped_twice"), stopped.context.get("not_run")) == ("1", "true")
    assert "stopped twice, not run" in str(stopped)
    said = json.loads(refused_line(stopped.context))
    assert (said.get("stopped_twice"), said.get("not_run")) == (1, True)


def test_the_once_more_s_record_names_the_entry_stopped_twice(rig: Rig) -> None:
    walk = _stopped_twice(rig)
    path = rig.root / "once" / ROUND_RECORD
    assert path.is_file(), "the once more's round.json is not written"
    record = json.loads(path.read_text())
    raw = walk._ledger("raw")[0]["round"]
    assert record == {
        "format": 1,
        "round": walk._ledger("once")[0]["round"],
        "status": "stopped_twice",
        "stopped_twice": 1,
        "entries": [0],
        "first": "stopped:error",
        "earlier_round": raw,
        "not_run": True,
    }


def test_every_later_start_of_the_once_more_says_it_again(rig: Rig) -> None:
    walk = _stopped_twice(rig)
    for _ in range(2):
        later = walk.step("start", out="once", plan=["clean"])
        assert isinstance(later, BaselineError)
        assert later.context["refused_because"] == "entry_stopped"
        assert later.context.get("stopped_twice") == "1"
        assert json.loads(refused_line(later.context)).get("not_run") is True
    assert len(walk.sessions) == 2


def test_a_stop_in_a_round_that_is_no_once_more_is_no_second_stop(rig: Rig) -> None:
    walk = Walk(rig)
    stopped = walk.step("start", plan=["error_after"])
    assert isinstance(stopped, BaselineError)
    assert "stopped_twice" not in stopped.context
    assert "stopped_twice" not in json.loads(refused_line(stopped.context))
    assert not (rig.root / "raw" / ROUND_RECORD).exists()


def test_a_once_more_whose_entry_is_recorded_says_no_second_stop(rig: Rig) -> None:
    walk = Walk(rig)
    walk.play(
        [
            ("start", {"plan": ["error_after"]}),
            ("once_more", {"out": "once", "plan": ["clean"], "taken_out": True}),
        ]
    )
    assert not isinstance(walk.outcomes[-1], BaselineError)
    assert json.loads((rig.root / "once" / ROUND_RECORD).read_text())["status"] == "done"


def test_a_once_more_whose_move_failed_is_no_second_stop_and_its_resume_records_it(
    rig: Rig,
) -> None:
    # A failed move's stop is one the round's resume settles: the once more is not over.
    walk = Walk(rig)
    walk.play(
        [
            ("start", {"plan": ["error_after"]}),
            (
                "once_more",
                {"out": "once", "plan": ["clean"], "taken_out": True, "move": "fails"},
            ),
        ]
    )
    stopped = walk.outcomes[-1]
    assert isinstance(stopped, BaselineError)
    assert stopped.context.get("stopped_twice") is None
    assert "stopped_twice" not in json.loads(refused_line(stopped.context))
    path = rig.root / "once" / ROUND_RECORD
    assert not path.exists() or json.loads(path.read_text()).get("status") != "stopped_twice"
    assert not isinstance(walk.step("start", out="once", plan=["clean"]), BaselineError)


def test_a_kill_between_the_second_stop_s_line_and_its_refusal_leaves_the_record_current(
    rig: Rig,
) -> None:
    # Killed after the stop's line, before the round's own refusal: no start has been
    # refused since, and the record says the second stop all the same.
    walk = Walk(rig)
    walk.play(
        [
            ("start", {"plan": ["error_after"]}),
            (
                "once_more",
                {
                    "out": "once",
                    "plan": ["error_after"],
                    "taken_out": True,
                    "kill_kind": "left_cleared",
                    "after": False,
                },
            ),
        ]
    )
    assert walk.outcomes[-1] == "killed"
    assert any(x.get("kind") == "stopped" for x in walk._ledger("once"))
    path = rig.root / "once" / ROUND_RECORD
    assert path.is_file(), "the once more's round.json is not written"
    assert json.loads(path.read_text()).get("status") == "stopped_twice"


def test_a_record_that_cannot_be_written_is_said_on_the_refused_line(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = runner._write_whole

    def write_whole(path: Path, data: bytes) -> None:
        if path.name == ROUND_RECORD:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real(path, data)

    monkeypatch.setattr(runner, "_write_whole", write_whole)
    stopped = _stopped_twice(rig).outcomes[-1]
    assert isinstance(stopped, BaselineError)
    said = json.loads(refused_line(stopped.context))
    assert (said.get("stopped_twice"), said.get("round_record")) == (1, "not_written")
