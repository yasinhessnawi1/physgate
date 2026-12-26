"""A person may accept a change of the policy limits whichever session of the run saw it first.

A role session's change was resolvable, but only once its end line was on the record. A change
that a review saw first, or a session a resume took up, halted the run for good, and so did a
role session's where the process stopped between the incident and the end line. The incident now
names who saw the change and the limits received (``limits``), and the command and the replay
are bound to that. For all of them:

- the person is shown the same comparison and types the same ``yes``;
- the field is written only where other limits are all that changed. Beside other managed
  settings, another catalog, other flags or a second finding there is none, and the halt is final;
- for a session a resume took up after its own end, only where that end recorded, in the place
  apart from every session, that the catalog, the flags and the managed settings were the run's;
- a review that ran under the changed limits gives no verdict and runs again;
- a line without the field keeps its bytes, and a log without it replays to the same state.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from accounted import reaccount
from design_review_rig import outcome_of
from loop_fakes import FakeDispatcher, KilledError, Rig, plan, usage
from test_a_change_of_policy_limits_is_resolved_on_the_record import (
    BEFORE,
    NOT_THE_RULE,
    _digest,
    _drive,
    _lines,
    _refused,
    _resolve,
    _write,
)
from test_a_session_end_s_findings_are_recorded_before_its_incidents_and_a_kill_writes_the_rest import (  # noqa: E501
    LeftBehind,
    dies_at,
    kinds,
    leftover,
    lines,
    outcome,
)
from test_a_session_s_findings_are_on_the_record_before_it_is_ended import EndedBySession

from physgate.orchestrator.dispatch import conditions_path, record_conditions
from physgate.orchestrator.events import (
    Halted,
    Incident,
    IncidentResolved,
    OsLayerChecked,
    Resumed,
    ReviewRan,
    ReviewUnavailable,
    RuleApplied,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, ReviewUnavailableError
from physgate.orchestrator.managed import ObservedTraffic, SessionManaged
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook
from physgate.orchestrator.protocols import (
    MessageUsage,
    ReadingSize,
    ReviewResult,
    SpecDefect,
)
from physgate.orchestrator.record import DecompositionSummary
from physgate.orchestrator.replay import replay
from physgate.oslayer.probe import Present

#: The run's own limits with one restriction gone: a change only a person may accept.
AFTER = NOT_THE_RULE["a restriction removed"]
OTHER = NOT_THE_RULE["a restriction loosened"]
SEEN = ObservedTraffic(
    served_catalog="off", served_catalog_reason="not_first_party", feature_flags="not reported off"
)
SERVED = SEEN.model_copy(
    update={"served_catalog": "not reported off", "served_catalog_reason": None}
)
DELIVERED = "remote managed settings were delivered into the session"


def _saw(limits: bytes | None, **more: Any) -> SessionManaged:  # noqa: ANN401 - its own fields
    given: dict[str, Any] = {"observed_traffic": SEEN, "managed_drift": None, **more}
    return SessionManaged(policy_limits_sha256=_digest(limits) if limits else None, **given)


def _started(
    run_dir: Path,
    dispatcher: FakeDispatcher,
    *ids: str,
    **overrides: Any,  # noqa: ANN401 - the run configuration's own fields
) -> Rig:
    """A run on 2.1.322 whose decomposition received ``BEFORE`` and saw ``SEEN``."""
    _write(run_dir / "decomposition" / "config" / "policy-limits.json", BEFORE)
    rig = Rig(
        run_dir, dispatcher=dispatcher, config_overrides={"claude_version": "2.1.322", **overrides}
    )
    loop = rig.open()
    loop.record.start(
        plan(*ids),
        decomposed=DecompositionSummary(
            session_id="d1",
            model="claude-sonnet-5",
            num_turns=1,
            subtasks=len(ids),
            interface_nodes=("iface.bus",),
            spec_commit="a" * 40,
            head_revision=1,
            policy_limits_sha256=_digest(BEFORE),
            observed_traffic=SEEN,
        ),
    )
    loop.close()
    return rig


def _sessions(*limits: bytes) -> dict[str, Any]:
    return {
        "policy": {n: _digest(data) for n, data in enumerate(limits, start=1)},
        "traffic": dict.fromkeys(range(1, len(limits) + 1), SEEN),
    }


def _review_files(run_dir: Path, sid: str, limits: bytes) -> Path:
    """What a review leaves beneath the review root the run recorded."""
    root = run_dir.parent / "reviews"
    (run_dir / "review_root.json").write_text(json.dumps({"review_root": str(root)}))
    path = root / sid / "session" / "config" / "policy-limits.json"
    _write(path, limits)
    return path


def _result(rig: Rig, sid: str, *managed: SessionManaged) -> ReviewResult:
    return ReviewResult(
        verdict="pass",
        finding="the change is sound",
        reviewer_model=rig.reviewer.model,
        session_id=sid,
        usage=(MessageUsage(message_id=f"m-{sid}", usage=usage(7)),),
        managed=managed,
    )


def _review_saw(tmp_path: Path, *managed: SessionManaged, **overrides: Any) -> Rig:  # noqa: ANN401
    """A run whose first review ran under ``managed``, a second one ready under ``AFTER``."""
    run_dir = tmp_path / "run"
    rig = _started(run_dir, FakeDispatcher(**_sessions(BEFORE, AFTER)), "s1", "s2", **overrides)
    _review_files(run_dir, "rev-1", AFTER)
    for call, sid in ((2, "rev-2"), (3, "rev-3")):
        rig.reviewer.results[call] = _result(rig, sid, _saw(AFTER))
    rig.reviewer.results[1] = _result(rig, "rev-1", *managed)
    return rig


def _incident(run_dir: Path) -> dict[str, Any]:
    (incident,) = _lines(run_dir, "incident")
    return incident


# ── a review ─────────────────────────────────────────────────────────────────


def test_a_change_a_review_saw_first_is_resolved_and_the_review_runs_again(tmp_path: Path) -> None:
    rig = _review_saw(tmp_path, _saw(AFTER))
    assert _drive(rig) == "halted"
    assert _incident(rig.run_dir)["limits"] == {
        "session_id": "rev-1",
        "kind": "review",
        "new_sha256": _digest(AFTER),
        "invocation": 1,
    }
    _, shown = _resolve(rig.run_dir)
    # The same comparison as for a role session's change, and what becomes of the review.
    assert '- "restrictions"."enforce_web_search_mcp_isolation"."allowed": false' in shown
    assert f"before: {_digest(BEFORE)}" in shown and f"after:  {_digest(AFTER)}" in shown
    assert any("rev-1" in line and "runs again" in line for line in shown), shown
    assert _drive(rig, resume=True) == "done"
    events = read_events(rig.run_dir / "events.jsonl")
    assert [e.point for e in events if isinstance(e, Resumed)] == ["verify_reading"]
    # The verdict given under the changed limits is on no line: the review ran again.
    assert [e.result.session_id for e in events if isinstance(e, ReviewRan)] == ["rev-2", "rev-3"]
    # Its try is closed on the record by a line that names it and holds no verdict.
    closed = _lines(rig.run_dir, "review_unavailable")
    assert [(line["session_id"], line["retry"]) for line in closed] == [("rev-1", True)]
    spent = {e["attribution"] for e in _lines(rig.run_dir, "tokens_used")}
    assert "reviewer:rev-1" in spent
    assert replay(events).policy_baseline == _digest(AFTER)


def test_a_review_with_no_verdict_that_saw_other_limits_is_owed_again_too(tmp_path: Path) -> None:
    rig = _review_saw(tmp_path, _saw(AFTER))
    del rig.reviewer.results[1]
    rig.reviewer.unavailable[1] = ReviewUnavailableError(
        "a required file was not read in full",
        cause="reading_incomplete",
        session_id="rev-1",
        reviewer_model=rig.reviewer.model,
        managed=(_saw(AFTER),),
    )
    assert _drive(rig) == "halted"
    _resolve(rig.run_dir)
    assert _drive(rig, resume=True) == "done"
    assert len(rig.reviewer.seen) == 3


@pytest.mark.parametrize("verdict", [True, False], ids=["a verdict", "no verdict"])
def test_the_line_that_closes_a_held_review_says_what_every_other_such_line_says(
    tmp_path: Path, verdict: bool
) -> None:
    present = Present(mechanism="bubblewrap", claude_version="2.1.322")
    level5 = {"autonomy": "level5", "queue_decisions": "act", "os_layer": present}
    rig = _review_saw(tmp_path, _saw(AFTER), **level5)
    loop = rig.open()
    loop.record.emit(OsLayerChecked(**loop.record.envelope(), state=present, as_recorded=None))
    loop.close()
    size = ReadingSize(
        transcript=20,
        earlier=0,
        diff=5,
        knowledge=10,
        rest=0,
        total=35,
        sessions=1,
        estimated_tokens=10,
    )
    said: dict[str, Any] = {
        "compactions": 2,
        "reading_size": size,
        "spec_defects": (SpecDefect(finding="no limit is stated", blocking=False),),
        "blocked_refused": 1,
    }
    if verdict:
        rig.reviewer.results[1] = rig.reviewer.results[1].model_copy(update=said)
    else:
        del rig.reviewer.results[1]
        rig.reviewer.unavailable[1] = ReviewUnavailableError(
            "no verdict",
            cause="no_verdict",
            session_id="rev-1",
            reviewer_model=rig.reviewer.model,
            managed=(_saw(AFTER),),
            **said,
        )
    assert _drive(rig) == "halted"
    events = _events(rig)
    (closed,) = [e for e in events if isinstance(e, ReviewUnavailable)]
    kept = {name: getattr(closed, name) for name in said if name != "blocked_refused"}
    assert kept == {name: value for name, value in said.items() if name != "blocked_refused"}
    # The rule's line comes before what it is about, as at every other review.
    rules = [e for e in events if isinstance(e, RuleApplied)]
    assert [e.rule for e in rules] == ["blocked_refused"] and rules[0].seq < closed.seq
    _resolve(rig.run_dir)
    assert _drive(rig, resume=True) == "done"


def test_a_change_at_a_review_s_repair_resume_names_that_invocation(tmp_path: Path) -> None:
    rig = _review_saw(tmp_path, _saw(BEFORE), _saw(AFTER), _saw(AFTER))
    assert _drive(rig) == "halted"
    incident = _incident(rig.run_dir)
    assert incident["limits"]["invocation"] == 2
    assert incident["detail"].startswith("review session rev-1 (invocation 2): ")
    _resolve(rig.run_dir)
    assert _drive(rig, resume=True) == "done"


#: What a review saw that is more, or other, than one change of the limits.
NOT_ALONE = {
    "another catalog in the same invocation": (_saw(AFTER, observed_traffic=SERVED),),
    "another catalog in a later invocation": (_saw(AFTER), _saw(AFTER, observed_traffic=SERVED)),
    "another catalog in an earlier invocation": (
        _saw(BEFORE, observed_traffic=SERVED),
        _saw(AFTER),
    ),
    "remote settings in the same invocation": (_saw(AFTER, managed_drift=DELIVERED),),
    "remote settings in a later invocation": (_saw(AFTER), _saw(AFTER, managed_drift=DELIVERED)),
    "a catalog that was not read": (_saw(AFTER, observed_traffic=None),),
    "two other sets of limits": (_saw(OTHER), _saw(AFTER)),
    "the run's own limits again after others": (_saw(AFTER), _saw(BEFORE)),
    "another catalog alone": (_saw(BEFORE, observed_traffic=SERVED),),
}


@pytest.mark.parametrize("case", NOT_ALONE)
def test_a_review_that_saw_anything_beside_one_change_of_limits_halts_for_good(
    tmp_path: Path, case: str
) -> None:
    rig = _review_saw(tmp_path, *NOT_ALONE[case])
    assert _drive(rig) == "halted"
    incident = _incident(rig.run_dir)
    assert incident["cause"] == "managed_settings_changed"
    assert "limits" not in incident
    _refused(rig.run_dir, "names no session that saw other limits and nothing else")
    assert outcome(rig.open().resume).startswith("raised RunStateError")


def test_a_review_s_change_is_refused_where_its_limits_are_not_on_disk_as_named(
    tmp_path: Path,
) -> None:
    rig = _review_saw(tmp_path, _saw(AFTER))
    assert _drive(rig) == "halted"
    path = _review_files(rig.run_dir, "rev-1", AFTER + b" ")
    _refused(rig.run_dir, "not on disk as it names them")
    path.unlink()
    _refused(rig.run_dir, "not on disk as it names them")


def test_limits_a_review_brought_in_are_what_a_later_change_is_compared_with(
    tmp_path: Path,
) -> None:
    # The second subtask's session receives yet other limits; those before them are on disk only
    # where the review left them.
    rig = _review_saw(tmp_path, _saw(AFTER))
    rig.dispatcher.policy[2] = _digest(OTHER)
    _write(rig.run_dir / "sessions" / "sess-2" / "config" / "policy-limits.json", OTHER)
    assert _drive(rig) == "halted"
    _resolve(rig.run_dir)
    assert _drive(rig, resume=True) == "halted"
    got = outcome_of(lambda: _resolve(rig.run_dir))
    assert isinstance(got, tuple), got
    resolved, shown = got
    assert (resolved.old_sha256, resolved.new_sha256) == (_digest(AFTER), _digest(OTHER))
    assert '+ "restrictions"."enforce_web_search_mcp_isolation"."allowed": false' in shown


# ── a session a resume took up ───────────────────────────────────────────────


def _taken_up(tmp_path: Path, *left: Any) -> Rig:  # noqa: ANN401 - the leftovers found
    run_dir = tmp_path / "run"
    rig = _started(run_dir, LeftBehind(left=list(left), **_sessions(AFTER, AFTER)), "s1")
    _write(run_dir / "sessions" / "left-1" / "config" / "policy-limits.json", AFTER)
    loop = rig.open()
    assert outcome(loop.run) == "halted"
    loop.close()
    return rig


def _left(sid: str = "left-1", **seen: Any) -> Any:  # noqa: ANN401 - the model's own fields
    given = {"policy_limits_sha256": _digest(AFTER), "conditions": _saw(AFTER), **seen}
    return leftover(sid, taken_up=True, **given)


def test_a_change_a_left_over_session_saw_first_is_resolved(tmp_path: Path) -> None:
    rig = _taken_up(tmp_path, _left())
    incident = _incident(rig.run_dir)
    assert incident["subtask_id"] is None
    assert incident["limits"] == {
        "session_id": "left-1",
        "kind": "leftover",
        "new_sha256": _digest(AFTER),
    }
    resolved, shown = _resolve(rig.run_dir)
    assert (resolved.subtask_id, resolved.session_id) == (None, "left-1")
    assert '- "restrictions"."enforce_web_search_mcp_isolation"."allowed": false' in shown
    assert any("left-over session left-1" in line for line in shown), shown
    # What the person's yes rests on is said: the word of the session's own end.
    assert any("catalog" in line and "own end recorded" in line for line in shown), shown
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.policy_baseline == _digest(AFTER) and state.halt_resumable()


def test_a_left_over_session_found_again_after_a_kill_is_no_second_incident(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    found = LeftBehind(left=[_left()], **_sessions(AFTER, AFTER))
    rig = _started(run_dir, found, "s1")
    _write(run_dir / "sessions" / "left-1" / "config" / "policy-limits.json", AFTER)
    loop = rig.open()

    def dead() -> None:
        raise KilledError

    # The incident is written, and the process dies before the session is ended.
    found.end_leftovers = dead  # type: ignore[method-assign]
    assert outcome(loop.run) == "killed"
    loop.close()
    del found.end_leftovers
    assert _drive(rig) == "halted"
    found_once = [line["limits"]["session_id"] for line in _lines(run_dir, "incident")]
    assert found_once == ["left-1"]
    _resolve(run_dir)


@pytest.mark.parametrize(
    "beside",
    [
        {"managed_drift": DELIVERED},
        {"held_out_seen": "c" * 32},
        {"placeholders_refused": "something stood there"},
        {"tampered": "a tail"},
        {"protected_changed": "a record changed"},
        {"os_layer_aborted": ("toolu_a",)},
        {"reaper_unverified": ("toolu_a",)},
        {"conditions": _saw(AFTER, observed_traffic=SERVED)},
    ],
    ids=lambda given: next(iter(given)),
)
def test_a_left_over_session_s_change_beside_another_finding_is_final(
    tmp_path: Path, beside: dict[str, Any]
) -> None:
    rig = _taken_up(tmp_path, _left(**beside))
    assert not any("limits" in i for i in _lines(rig.run_dir, "incident"))
    assert len(_lines(rig.run_dir, "incident")) == 2
    _refused(rig.run_dir, "only a run halted on one")


def test_two_left_over_sessions_that_saw_the_change_are_two_findings_and_final(
    tmp_path: Path,
) -> None:
    rig = _taken_up(tmp_path, _left(), _left("left-2"))
    _refused(rig.run_dir, "only a run halted on one")


def test_a_left_over_session_whose_two_records_of_its_limits_disagree_is_final(
    tmp_path: Path,
) -> None:
    rig = _taken_up(tmp_path, _left(policy_limits_unsure="its two records disagree"))
    assert "limits" not in _incident(rig.run_dir)
    _refused(rig.run_dir, "names no session that saw other limits and nothing else")


@pytest.mark.parametrize(
    "conditions", [None, _saw(AFTER, observed_traffic=None)], ids=["no record", "log not read"]
)
def test_a_left_over_session_whose_end_does_not_say_the_limits_alone_changed_is_final(
    tmp_path: Path, conditions: SessionManaged | None
) -> None:
    rig = _taken_up(tmp_path, _left(conditions=conditions))
    incident = _incident(rig.run_dir)
    assert "policy limits changed" in incident["detail"] and "limits" not in incident
    _refused(rig.run_dir, "names no session that saw other limits and nothing else")


def test_a_left_over_session_that_saw_another_catalog_alone_halts_as_at_its_own_end(
    tmp_path: Path,
) -> None:
    same = {"policy_limits_sha256": _digest(BEFORE)}
    rig = _taken_up(tmp_path, _left(**same, conditions=_saw(BEFORE, observed_traffic=SERVED)))
    incident = _incident(rig.run_dir)
    assert incident["detail"].startswith("leftover session left-1: the served catalog")
    _refused(rig.run_dir, "names no session that saw other limits and nothing else")


@dataclass
class EndedOnDisk(EndedBySession):
    """The first session received ``AFTER`` its end is on disk, and the stop is the real one."""

    #: What that end recorded of the conditions the session ran under, if it did.
    recorded: SessionManaged | None = None

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        first = not self.requests
        report = super().run(request, on_spawn)
        if first:
            assert self.real_dir is not None
            limits = self.real_dir / "sessions" / "sess-1" / "config" / "policy-limits.json"
            _write(limits, AFTER)
            if self.recorded is not None:
                record_conditions(self.real_dir, "sess-1", self.recorded)
        return report


def _killed_after_the_end(tmp_path: Path, recorded: SessionManaged | None) -> Rig:
    """The first session was ended on disk, and the process died before the loop's first line."""
    run_dir = tmp_path / "run"
    ended = EndedOnDisk(
        real_dir=run_dir, stream="nothing", recorded=recorded, **_sessions(AFTER, AFTER)
    )
    rig = _started(run_dir, ended, "s1")
    rig.reviewer.results[1] = _result(rig, "rev-1", _saw(AFTER))
    loop = rig.open()
    emit = loop._emit  # noqa: SLF001

    def dying(event: Any) -> None:  # noqa: ANN401 - any line the loop writes
        if ended.requests and event.kind != "session_spawned":
            raise KilledError
        emit(event)

    loop._emit = dying  # type: ignore[method-assign]  # noqa: SLF001
    assert outcome(loop.run) == "killed"
    loop.close()
    return rig


def test_a_run_whose_left_over_session_saw_the_change_goes_on_once_a_person_accepts_it(
    tmp_path: Path,
) -> None:
    rig = _killed_after_the_end(tmp_path, _saw(AFTER))
    loop = rig.open()
    assert "a person resolves that before any resume" in outcome(loop.resume)
    loop.close()
    assert _incident(rig.run_dir)["limits"]["session_id"] == "sess-1"
    _resolve(rig.run_dir)
    assert _drive(rig, resume=True) == "done"
    # The left-over session's work is not taken: the attempt started again with a new session.
    assert [e["session_id"] for e in _lines(rig.run_dir, "session_ended")] == ["sess-2"]
    assert replay(_events(rig)).policy_baseline == _digest(AFTER)


SYSTEM = "the system managed path /etc/managed-settings.json changed"


@pytest.mark.parametrize(
    "recorded",
    [
        None,
        _saw(AFTER, observed_traffic=SERVED),
        _saw(AFTER, managed_drift=SYSTEM),
        _saw(OTHER),
        _saw(None),
    ],
    ids=["no record", "another catalog", "a system file changed", "other limits", "no limits"],
)
def test_a_left_over_session_whose_own_end_saw_more_or_other_than_the_change_is_final(
    tmp_path: Path, recorded: SessionManaged | None
) -> None:
    rig = _killed_after_the_end(tmp_path, recorded)
    loop = rig.open()
    outcome(loop.resume)
    loop.close()
    assert _lines(rig.run_dir, "incident")
    assert not any("limits" in i for i in _lines(rig.run_dir, "incident"))
    got = outcome_of(lambda: _resolve(rig.run_dir))
    assert not isinstance(got, tuple), got
    loop = rig.open()
    assert outcome(loop.resume).startswith("raised RunStateError")
    loop.close()


@pytest.mark.parametrize("text", ["{", "[]", "{}", None], ids=["cut", "list", "empty", "link"])
def test_a_record_of_the_conditions_that_is_not_one_is_none(
    tmp_path: Path, text: str | None
) -> None:
    rig = _killed_after_the_end(tmp_path, _saw(AFTER))
    path = conditions_path(rig.run_dir, "sess-1")
    if text is None:
        path.rename(tmp_path / "elsewhere")
        path.symlink_to(tmp_path / "elsewhere")
    else:
        path.write_text(text)
    loop = rig.open()
    outcome(loop.resume)
    loop.close()
    assert "limits" not in _incident(rig.run_dir)


# ── a role session, its end line written or not ──────────────────────────────


def _role(tmp_path: Path, *, kill: tuple[int, str] | None, **shown: Any) -> Rig:  # noqa: ANN401
    run_dir = tmp_path / "run"
    given = {**_sessions(AFTER, AFTER, AFTER), **shown}
    rig = _started(run_dir, FakeDispatcher(**given), "s1")
    for n in (1, 2, 3):
        _write(run_dir / "sessions" / f"sess-{n}" / "config" / "policy-limits.json", AFTER)
    for n in (1, 2, 3):
        rig.reviewer.results[n] = _result(rig, f"rev-{n}", _saw(AFTER))
    loop = rig.open()
    if kill is not None:
        dies_at(loop, *kill)
    assert outcome(loop.run) == ("halted" if kill is None else "killed")
    loop.close()
    return rig


@pytest.mark.parametrize("before", ["tokens_used", "session_ended"])
def test_a_stop_between_the_incident_and_the_end_line_leaves_a_change_a_person_may_accept(
    tmp_path: Path, before: str
) -> None:
    rig = _role(tmp_path, kill=(1, before))
    assert kinds(lines(rig)).count("session_ended") == 0
    # The next process writes the halt the record owes, and stops there.
    assert _drive(rig, resume=True) == "halted"
    _, shown = _resolve(rig.run_dir)
    assert any("no end line" in line and "starts again" in line for line in shown), shown
    assert _drive(rig, resume=True) == "done"
    events = read_events(rig.run_dir / "events.jsonl")
    # The session's work is never judged: the attempt starts again, with a new session.
    assert [e.point for e in events if isinstance(e, Resumed)] == ["resolve"]
    assert [e["session_id"] for e in _lines(rig.run_dir, "session_ended")] == ["sess-2"]


def test_a_role_session_that_saw_another_catalog_beside_other_limits_is_final(
    tmp_path: Path,
) -> None:
    rig = _role(tmp_path, kill=None, traffic={1: SERVED})
    incident = _incident(rig.run_dir)
    assert "limits" not in incident
    assert "policy limits changed" in incident["detail"] and "catalog" in incident["detail"]
    _refused(rig.run_dir, "names no session that saw other limits and nothing else")


def test_the_rule_does_not_take_an_added_restriction_beside_another_catalog(
    tmp_path: Path,
) -> None:
    from test_a_change_of_policy_limits_is_resolved_on_the_record import (  # noqa: PLC0415
        AFTER as STRICTER,
    )

    run_dir = tmp_path / "run"
    shown = _sessions(STRICTER) | {"traffic": {1: SERVED}}
    rig = _started(run_dir, FakeDispatcher(**shown), "s1")
    _write(run_dir / "sessions" / "sess-1" / "config" / "policy-limits.json", STRICTER)
    assert _drive(rig) == "halted"
    assert _lines(run_dir, "incident_resolved") == []


# ── the record ───────────────────────────────────────────────────────────────


def _events(rig: Rig) -> list[Any]:
    return read_events(rig.run_dir / "events.jsonl")


@pytest.mark.parametrize("who", ["review", "leftover", "role"])
def test_the_replay_holds_a_resolution_to_who_saw_the_change_and_what_was_received(
    tmp_path: Path, who: str
) -> None:
    rig = {
        "review": lambda: _review_saw(tmp_path, _saw(AFTER)),
        "leftover": lambda: _taken_up(tmp_path, _left()),
        "role": lambda: _role(tmp_path, kill=None),
    }[who]()
    if who == "review":
        assert _drive(rig) == "halted"
    _resolve(rig.run_dir)
    events = _events(rig)
    replay(events)
    *head, resolved = events
    assert isinstance(resolved, IncidentResolved)
    for forged in (
        resolved.model_copy(update={"session_id": "sess-9"}),
        resolved.model_copy(update={"new_sha256": _digest(OTHER)}),
        resolved.model_copy(update={"subtask_id": "s7"}),
    ):
        with pytest.raises(CorruptEventLogError):
            replay([*head, forged])
    at = next(i for i, e in enumerate(head) if isinstance(e, Incident))
    seen = head[at].limits
    assert seen is not None
    # The incident's words say another change, or more than it: the field does not carry it.
    # The field names other limits than the words, or is gone from a review's or a leftover's.
    rewritten = [
        head[at].model_copy(update={"detail": head[at].detail + "; and more"}),
        head[at].model_copy(update={"detail": head[at].detail + "\n"}),
        head[at].model_copy(
            update={"limits": seen.model_copy(update={"new_sha256": _digest(OTHER)})}
        ),
    ]
    if who != "role":
        rewritten.append(head[at].model_copy(update={"limits": None}))
    for incident in rewritten:
        with pytest.raises(CorruptEventLogError):
            replay([*head[:at], incident, *head[at + 1 :], resolved])


def test_a_role_session_s_end_line_that_shows_other_limits_than_its_incident_is_not_resolved(
    tmp_path: Path,
) -> None:
    rig = _role(tmp_path, kill=None)
    _resolve(rig.run_dir)
    events = _events(rig)
    at = next(i for i, e in enumerate(events) if e.kind == "session_ended")
    ended = events[at].model_copy(update={"policy_limits_sha256": _digest(OTHER)})
    with pytest.raises(CorruptEventLogError):
        replay([*events[:at], ended, *events[at + 1 :]])


def test_a_log_from_before_the_field_is_resolved_by_its_end_line_and_keeps_its_bytes(
    tmp_path: Path,
) -> None:
    rig = _role(tmp_path, kill=None)
    log = rig.run_dir / "events.jsonl"
    old = [{k: v for k, v in row.items() if k != "limits"} for row in lines(rig)]
    log.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in old))
    reaccount(rig.run_dir)  # the run's write account names the lines as an earlier version's
    # As the writer writes a line, every one is what it was: nothing is added to it.
    again = [event.model_dump_json() for event in read_events(log)]
    assert again == log.read_text().splitlines()
    _resolve(rig.run_dir)
    assert _drive(rig, resume=True) == "done"


def test_only_a_change_of_managed_settings_names_who_saw_other_limits(tmp_path: Path) -> None:
    rig = _role(tmp_path, kill=None)
    row = _incident(rig.run_dir)
    Incident.model_validate_json(json.dumps(row))
    review = {**row["limits"], "kind": "review", "invocation": 1}
    left = {**row["limits"], "kind": "leftover"}
    for given in (
        {"cause": "held_out_read"},
        {"limits": {**row["limits"], "invocation": 1}},
        {"limits": {**review, "invocation": None}},
        {"limits": left},  # no subtask's
        {"subtask_id": None},
        {"subtask_id": None, "limits": review},
    ):
        with pytest.raises(ValueError):  # noqa: PT011 - any refusal of the line
            Incident.model_validate_json(json.dumps(row | given))


def test_a_run_killed_before_a_review_s_incident_runs_the_review_again_and_finds_it_again(
    tmp_path: Path,
) -> None:
    rig = _review_saw(tmp_path, _saw(AFTER))
    loop = rig.open()
    dies_at(loop, 1, "incident")
    assert outcome(loop.run) == "killed"
    loop.close()
    assert _drive(rig, resume=True) == "halted"
    assert _incident(rig.run_dir)["limits"]["session_id"] == "rev-2"
    assert not any(isinstance(e, ReviewRan) for e in _events(rig))
    assert any(isinstance(e, Halted) for e in _events(rig))
