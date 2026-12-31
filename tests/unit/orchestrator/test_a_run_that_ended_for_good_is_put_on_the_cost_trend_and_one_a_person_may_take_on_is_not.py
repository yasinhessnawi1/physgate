"""A run whose halt nothing can lift is over, and its cost may be put on the trend.

The trend takes a run once, when it spends no more. Any halted run used to be refused, and one
that ended for good (its stream tampered with, its account past settling, its disk full) for ever,
with words that said it was not over. A run that a resume or a person may still take on is
refused as before, and which those are is held here to what the command that resolves an incident
takes and to what a resume refuses.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from design_review_rig import outcome_of
from loop_fakes import FakeDispatcher, Rig
from test_a_change_of_policy_limits_is_resolved_on_the_record import BEFORE
from test_a_change_of_policy_limits_is_resolved_on_the_record import _rig as limits_rig
from test_a_change_of_policy_limits_is_resolved_whichever_session_saw_it_first import (
    AFTER,
    SERVED,
    _left,
    _review_saw,
    _saw,
    _taken_up,
)
from test_a_run_stopped_before_a_session_s_first_hook_is_released_by_a_person_only_under_the_sandbox import (  # noqa: E501
    _halted as _stopped_before_its_first_hook,
)
from unreconciled_rig import STREAM_BYTES, UnreconciledDispatcher, drive, rig

from physgate.evaluation.observe.cost import require_ended, require_over
from physgate.evaluation.observe.exceptions import NotEndedError, TrendError
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.incident import record_resolution

#: Limits with a restriction gone: never the rule's to resolve, so a person's.
LOOSER = json.dumps({"restrictions": {}}).encode()


def _account(root: Path, *, short: bool = False) -> Rig:
    made = rig(root, "halt", dispatcher=UnreconciledDispatcher(short=short))
    sdir = root / "sessions" / "sess-1"
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "stdout.jsonl").write_bytes(STREAM_BYTES)
    return made


#: Runs halted on an incident that the command for it resolves.
FOR_A_PERSON: dict[str, Callable[[Path], Rig]] = {
    "an account one line settles": _account,
    "other policy limits": lambda root: limits_rig(root, {1: LOOSER}),
}
#: Runs halted on an incident that no command resolves.
FOR_NOBODY: dict[str, Callable[[Path], Rig]] = {
    "an account no line settles": lambda root: _account(root, short=True),
    "a tampered stream": lambda root: rig(
        root, "halt", dispatcher=FakeDispatcher(tampered={1: "a forged tail"})
    ),
    "other managed settings": lambda root: rig(
        root, "halt", dispatcher=FakeDispatcher(drift={1: "remote managed settings were delivered"})
    ),
    "other policy limits beside other settings": lambda root: limits_rig(
        root, {1: LOOSER}, drift={1: "remote managed settings were delivered"}
    ),
}


def _refused(run_dir: Path) -> TrendError | None:
    try:
        require_over(run_dir)
    except TrendError as refused:
        return refused
    return None


def _resolve(run_dir: Path) -> None:
    record_resolution(
        run_dir,
        by="a person",
        reason="read by hand",
        confirm=lambda _: "yes",
        notice=lambda _: None,
    )


@pytest.mark.parametrize("case", FOR_NOBODY)
def test_a_run_halted_on_an_incident_nobody_may_resolve_is_over(tmp_path: Path, case: str) -> None:
    made = FOR_NOBODY[case](tmp_path)
    assert drive(made) == "halted"
    refused = _refused(tmp_path)
    assert refused is None, f"nothing can take the run on, and its cost is refused: {refused}"
    # What says that nothing can: the command that resolves an incident, and the resume.
    assert isinstance(outcome_of(lambda: _resolve(tmp_path)), RunStateError)
    assert isinstance(outcome_of(lambda: drive(made, resume=True)), RunStateError)


@pytest.mark.parametrize("case", FOR_A_PERSON)
def test_a_run_halted_on_an_incident_a_person_may_resolve_is_not_over(
    tmp_path: Path, case: str
) -> None:
    made = FOR_A_PERSON[case](tmp_path)
    assert drive(made) == "halted"
    refused = _refused(tmp_path)
    assert refused is not None and refused.context["next_step"] == "halted"
    # Nor once it is resolved, when a resume takes it on; it is over once that has ended.
    _resolve(tmp_path)
    assert _refused(tmp_path) is not None
    assert outcome_of(lambda: drive(made, resume=True)) in ("done", "halted")


@pytest.mark.parametrize("case", [*FOR_A_PERSON, *FOR_NOBODY])
def test_a_halted_run_is_compared_with_another_only_where_nobody_may_take_it_on(
    tmp_path: Path, case: str
) -> None:
    assert drive((FOR_A_PERSON | FOR_NOBODY)[case](tmp_path)) == "halted"
    if case in FOR_NOBODY:
        require_ended(tmp_path)
        return
    with pytest.raises(NotEndedError, match="physgate incident resolve") as refused:
        require_ended(tmp_path)
    assert refused.value.context.get("stopped_on") == "person"


def _review_that_saw_other_limits(root: Path) -> Rig:
    made = _review_saw(root, _saw(AFTER))
    assert drive(made) == "halted"
    return made


#: Runs that stand halted on what no role session's end line shows, and that a person may release.
SEEN_ELSEWHERE: dict[str, Callable[[Path], Rig]] = {
    "other limits a review saw": _review_that_saw_other_limits,
    "other limits a left-over session saw": lambda root: _taken_up(root, _left()),
    "a session stopped before its first hook": _stopped_before_its_first_hook,
}


@pytest.mark.parametrize("case", SEEN_ELSEWHERE)
def test_a_run_a_person_may_release_is_not_over_whichever_session_the_halt_is_about(
    tmp_path: Path, case: str
) -> None:
    run_dir = SEEN_ELSEWHERE[case](tmp_path).run_dir
    refused = _refused(run_dir)
    assert refused is not None and "is not over" in str(refused), refused
    _resolve(run_dir)
    refused = _refused(run_dir)
    assert refused is not None and "is not over" in str(refused), refused


def test_a_left_over_session_s_other_limits_beside_another_catalog_end_the_run(
    tmp_path: Path,
) -> None:
    seen = _left(conditions=_saw(AFTER, observed_traffic=SERVED))
    run_dir = _taken_up(tmp_path, seen).run_dir
    refused = _refused(run_dir)
    assert refused is None or "ended for good" in str(refused), refused
    assert isinstance(outcome_of(lambda: _resolve(run_dir)), RunStateError)


def test_limits_gone_from_the_disk_leave_the_run_a_person_s(tmp_path: Path) -> None:
    """The record still supports the resolution, and the file may be put back."""
    limits = tmp_path / "decomposition" / "config" / "policy-limits.json"
    assert drive(FOR_A_PERSON["other policy limits"](tmp_path)) == "halted"
    limits.unlink()
    assert isinstance(outcome_of(lambda: _resolve(tmp_path)), RunStateError)
    assert _refused(tmp_path) is not None
    limits.write_bytes(BEFORE)
    _resolve(tmp_path)


def test_an_incident_a_person_may_resolve_beside_another_is_nobody_s(tmp_path: Path) -> None:
    """The command and the replay resolve one incident alone, so a second one ends the run."""
    made = FOR_A_PERSON["other policy limits"](tmp_path)
    assert drive(made) == "halted"
    assert _refused(tmp_path) is not None
    log = tmp_path / "events.jsonl"
    lines = [json.loads(raw) for raw in log.read_bytes().splitlines()]
    at = next(i for i, line in enumerate(lines) if line["kind"] == "incident")
    # Only a change of managed settings names who saw other limits.
    first = {name: value for name, value in lines[at].items() if name != "limits"}
    other = first | {"cause": "trajectory_tampered", "detail": "a forged tail"}
    lines.insert(at, other)
    log.write_text("".join(json.dumps(line | {"seq": n}) + "\n" for n, line in enumerate(lines)))
    assert _refused(tmp_path) is None
    assert isinstance(outcome_of(lambda: _resolve(tmp_path)), RunStateError)


def _halted_after_its_session(root: Path, reason: str) -> None:
    """The run as far as its first session's end, then a halt for ``reason``."""
    assert drive(rig(root, "halt", dispatcher=FakeDispatcher())) == "done"
    log = root / "events.jsonl"
    kept = log.read_bytes().splitlines(keepends=True)
    ended = next(i for i, raw in enumerate(kept) if json.loads(raw)["kind"] == "session_ended")
    last = json.loads(kept[ended])
    halt = {k: last[k] for k in ("ts", "run_id", "gate_mode")}
    halt |= {"seq": last["seq"] + 1, "kind": "halted", "reason": reason, "detail": "it stopped"}
    log.write_bytes(b"".join(kept[: ended + 1]) + json.dumps(halt).encode() + b"\n")


@pytest.mark.parametrize(
    ("reason", "over"),
    [
        ("disk_full", True),
        ("infrastructure_exhausted", False),
        ("credential_refused", False),
        ("os_layer_unavailable", False),
    ],
)
def test_a_halt_a_resume_goes_on_from_is_no_end_and_any_other_is(
    tmp_path: Path, reason: str, over: bool
) -> None:
    _halted_after_its_session(tmp_path, reason)
    assert (_refused(tmp_path) is None) is over


def test_a_run_that_ended_for_good_with_every_session_ended_is_over(tmp_path: Path) -> None:
    _halted_after_its_session(tmp_path, "disk_full")
    log = tmp_path / "events.jsonl"
    lines = [json.loads(raw) for raw in log.read_bytes().splitlines()]
    at = next(i for i, line in enumerate(lines) if line["kind"] == "session_ended")
    spawned = {k: lines[at][k] for k in ("ts", "run_id", "gate_mode", "session_id")}
    spawned |= {"kind": "session_spawned", "pid": 7, "started": "then"}
    lines.insert(at, spawned)
    log.write_text("".join(json.dumps(line | {"seq": n}) + "\n" for n, line in enumerate(lines)))
    assert _refused(tmp_path) is None


def test_a_run_that_ended_for_good_with_a_session_left_open_is_refused_saying_so(
    tmp_path: Path,
) -> None:
    """No resume reads the session any more, so the figure may stay too low."""
    _halted_after_its_session(tmp_path, "disk_full")
    log = tmp_path / "events.jsonl"
    *kept, halt = map(json.loads, log.read_bytes().splitlines())
    lost = {k: halt[k] for k in ("ts", "run_id", "gate_mode")}
    lost |= {"kind": "session_spawned", "session_id": "lost-1", "pid": 7, "started": "then"}
    lines = [*kept, lost | {"seq": halt["seq"]}, halt | {"seq": halt["seq"] + 1}]
    log.write_text("".join(json.dumps(line) + "\n" for line in lines))
    refused = _refused(tmp_path)
    assert refused is not None and "not over" not in str(refused)
    assert refused.context["sessions"] == "lost-1"
