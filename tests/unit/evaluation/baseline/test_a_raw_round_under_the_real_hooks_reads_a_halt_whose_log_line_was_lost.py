"""A raw round under the real hooks reads a withheld-file halt whose one log line was lost.

The sentinel saves its halt in its own record and only then writes the line the raw arm's record
is read from. Where that one append is lost (a full disk for that write, the hook's process
killed between the two), the arm's check after the stop finds a sentinel already halted, which
refuses and needs nothing more, and the log holds no ``withheld`` line. The record said no
halt, and the trial was scored and counted.

The real runner with the real raw arm, as the rows beside these run it; the lost append stands
as a log the session's own end hook cannot write and the arm's check after it can. The halt is
now read from what a lost append cannot hide: the sentinel's own saved record, kept by the
session's clearing before that record is removed, and the halted sentinel's own refusal.

An ordinary refused read of a held-out root is the defence working: the sentinel has not
halted, nothing of the above says so, and the trial is counted as before.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_a_raw_round_under_the_real_hooks_trips_the_withheld_check_only_where_a_session_made_its_cause import (  # noqa: E501
    HALT,
    RealArm,
    _ledger,
    _round,
)

from physgate.evaluation.baseline.runner import BaselineError
from physgate.evaluation.per_role.arms.raw import withheld_halt
from physgate.hooks import sentinel
from physgate.hooks.state import LOG_NAME

LOST = ("start", "second name", "log cannot be appended", "end", "log can be appended")


@pytest.mark.parametrize("left", ["the name left standing", "the name removed"])
def test_a_halt_whose_log_line_was_lost_still_stops_the_round(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch, left: str
) -> None:
    steps = LOST if left == "the name left standing" else (*LOST, "remove second name")
    arm = RealArm(outside_tmp, {1: steps})
    got, _made, _runs = _round(outside_tmp, monkeypatch, arm)
    said = arm.sessions[0]
    # The session's own end check found the second name and halted; its line was never written.
    assert "withheld" not in said["logged"], said
    assert said["sentinel_after_stop"] is None, said
    # What the arm's check after the stop wrote: the halted sentinel's own refusal, in the
    # halt's own words, as the real hook runtime logs it.
    head = sentinel.LINKED.split("{paths}", maxsplit=1)[0]
    assert [hook for hook, reason in said["refusals"] if str(reason).startswith(head)] == [
        "sentinel"
    ], said
    assert said[HALT] is True, "a session whose sentinel halted on the check says it did not"
    assert isinstance(got, BaselineError), f"a halted session's trial was counted: {got!r}"
    assert got.context["refused_because"] == HALT, got
    stops = [why for kind, why in _ledger(outside_tmp) if kind == "stopped"]
    assert stops == [HALT] and arm.calls == 1


def test_an_ordinary_refused_read_of_a_held_out_root_is_no_halt(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm = RealArm(outside_tmp, {1: ("start", "read held out", "end")})
    got, _made, _runs = _round(outside_tmp, monkeypatch, arm)
    first = arm.sessions[0]
    # The hooks refused the read (exit 2) and logged it; the sentinel never halted.
    assert ["PreToolUse", 2] in first["exits"], first
    assert "refuse" in first["logged"] and "withheld" not in first["logged"], first
    assert first["exits"][-1] == ["SessionEnd", 0], first
    assert first[HALT] is False, "the defence working was read as a halt"
    assert not isinstance(got, Exception), got
    assert [kind for kind, _ in _ledger(outside_tmp)].count("recorded") == 3


def test_a_halt_none_of_whose_lines_could_be_written_still_stops_the_round(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The log can never be appended, through the arm's own check after the stop too: no line
    # of any kind, and only the sentinel's saved record holds the halt.
    arm = RealArm(outside_tmp, {1: LOST[:-1]})
    got, _made, _runs = _round(outside_tmp, monkeypatch, arm)
    said = arm.sessions[0]
    assert said["logged"] == [], said
    assert said[HALT] is True, "a session whose sentinel halted on the check says it did not"
    assert isinstance(got, BaselineError), f"a halted session's trial was counted: {got!r}"
    assert got.context["refused_because"] == HALT, got
    assert [why for kind, why in _ledger(outside_tmp) if kind == "stopped"] == [HALT]


# ------------------------------------------------ the reader, on what each witness leaves

HALTED = sentinel.LINKED.format(paths="a")


def _state(tmp: Path, *lines: dict[str, Any], saved: Any = None, kept: Any = None) -> Path:  # noqa: ANN401
    state = tmp / "session" / "state"
    state.mkdir(parents=True)
    if lines:
        (state / LOG_NAME).write_text("".join(json.dumps(x) + "\n" for x in lines))
    if saved is not None:
        record = state / "sessions" / "s-1" / "sentinel"
        record.mkdir(parents=True)
        (record / "baseline.json").write_text(
            saved if isinstance(saved, str) else json.dumps(saved)
        )
    if kept is not None:
        (tmp / "session" / "withheld_halt.json").write_text(kept)
    return state


def test_a_halted_sentinel_s_own_refusal_is_read_as_the_halt(tmp_path: Path) -> None:
    refusal = {"hook": "sentinel", "event": "SessionEnd", "decision": "refuse", "reason": HALTED}
    assert withheld_halt(_state(tmp_path, refusal)) is True


@pytest.mark.parametrize(
    "line",
    [
        # Another hook's refusal of a read, in whatever words, the halt's own among them.
        {"hook": "read_guard", "event": "PreToolUse", "decision": "refuse", "reason": HALTED},
        # The sentinel's refusal for a halt of another kind.
        {"hook": "sentinel", "event": "SessionEnd", "decision": "refuse", "reason": "halted"},
        # The sentinel saying the words under another decision.
        {"hook": "sentinel", "event": "SessionEnd", "decision": "changed", "reason": HALTED},
        {"hook": "sentinel", "event": "SessionEnd", "decision": "refuse", "reason": ["a"]},
    ],
)
def test_no_other_refusal_is_read_as_the_halt(tmp_path: Path, line: dict[str, Any]) -> None:
    assert withheld_halt(_state(tmp_path, line)) is False


def test_the_sentinel_s_saved_halt_is_read_where_no_line_and_no_clearing_kept_it(
    tmp_path: Path,
) -> None:
    assert withheld_halt(_state(tmp_path, saved={"halted": HALTED})) is True


@pytest.mark.parametrize(
    "saved", [{"halted": sentinel.HALTED.format(paths="a")}, {}, {"halted": 1}]
)
def test_a_saved_record_that_holds_no_such_halt_says_none(tmp_path: Path, saved: Any) -> None:  # noqa: ANN401
    assert withheld_halt(_state(tmp_path, saved=saved)) is False


@pytest.mark.parametrize("saved", ["{not a record", "[1]"])
def test_a_saved_record_that_cannot_be_read_cannot_say(tmp_path: Path, saved: str) -> None:
    assert withheld_halt(_state(tmp_path, saved=saved)) is None


def test_a_saved_record_that_cannot_be_read_does_not_hide_a_line_that_says_so(
    tmp_path: Path,
) -> None:
    found = {"hook": "sentinel", "event": "SessionEnd", "decision": "withheld", "paths": ["a"]}
    assert withheld_halt(_state(tmp_path, found, saved="{not a record")) is True


def test_what_the_clearing_kept_is_read_once_the_sentinel_s_record_is_gone(tmp_path: Path) -> None:
    assert withheld_halt(_state(tmp_path, kept=json.dumps({"withheld_halt": True}))) is True


@pytest.mark.parametrize("kept", [json.dumps({"withheld_halt": None}), "{torn", json.dumps([1])])
def test_what_the_clearing_kept_of_a_record_it_could_not_read_cannot_say(
    tmp_path: Path, kept: str
) -> None:
    assert withheld_halt(_state(tmp_path, kept=kept)) is None
