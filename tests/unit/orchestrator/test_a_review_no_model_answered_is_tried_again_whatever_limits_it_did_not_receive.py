"""A review whose connection dropped before it fetched its limits is tried again, not held.

On a pin whose reviews report the limits they received, such a review left no limits file. That
was read as a change of the account's limits and halted the run for good, for a network fault. The
reviewer now marks an invocation (``limits_unjudged``) that ended for the machine, that no model
answered and that left no limits, all three, as a role session's end is marked. The loop does not
hold that invocation's missing limits to the run's, and its normal retry follows.

Everything else about the invocation is judged as before: limits it did leave, managed settings,
the catalog and the flags. A log that never names the catalog is no reading of it as off, and an
unconfirmed stop is no reading at all: both still halt.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, Rig
from test_a_change_of_policy_limits_is_resolved_on_the_record import (
    BEFORE,
    _digest,
    _drive,
    _lines,
)
from test_a_change_of_policy_limits_is_resolved_whichever_session_saw_it_first import (
    AFTER,
    DELIVERED,
    SEEN,
    SERVED,
    _result,
    _saw,
    _sessions,
    _started,
)
from test_a_session_end_s_findings_are_recorded_before_its_incidents_and_a_kill_writes_the_rest import (  # noqa: E501
    outcome,
)

from physgate.orchestrator.events import Merged, ReviewUnavailable, read_events
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.managed import SessionManaged
from physgate.orchestrator.protocols import ReviewResult

WHY = "the session ended api_error before any model answered it and left no policy limits"


def _dropped(**more: object) -> SessionManaged:
    """What the reviewer reads of an invocation that met all three conditions."""
    return _saw(None, **{"limits_unjudged": WHY, **more})


def _ended(rig: Rig, *managed: SessionManaged, cause: str = "infrastructure") -> None:
    rig.reviewer.unavailable[1] = ReviewUnavailableError(
        "the session ended with api_error",
        cause=cause,  # type: ignore[arg-type]
        session_id="rev-1",
        reviewer_model=rig.reviewer.model,
        managed=managed,
        session_cause="api_error" if cause == "infrastructure" else None,
    )


def _rig(tmp_path: Path) -> Rig:
    rig = _started(tmp_path / "run", FakeDispatcher(**_sessions(BEFORE)), "s1")
    rig.reviewer.results[2] = _result(rig, "rev-2", _saw(BEFORE))
    return rig


def test_a_review_dropped_before_its_limits_is_recorded_and_tried_again(tmp_path: Path) -> None:
    rig = _rig(tmp_path)
    _ended(rig, _dropped())
    assert _drive(rig) == "done"
    events = read_events(rig.run_dir / "events.jsonl")
    (tried,) = [e for e in events if isinstance(e, ReviewUnavailable)]
    # Its missing limits are on the record, and so is why they were not judged.
    assert tried.retry and tried.managed == (_dropped(),)
    assert _lines(rig.run_dir, "incident") == []
    assert len([e for e in events if isinstance(e, Merged)]) == 1


def test_a_repair_resume_dropped_after_an_invocation_under_the_run_s_limits_is_too(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    _ended(rig, _saw(BEFORE), _dropped())
    assert _drive(rig) == "done"


#: One condition gone, or something else that differs: each still halts for good.
STILL_HELD: dict[str, tuple[tuple[SessionManaged, ...], str]] = {
    "it is not marked": ((_saw(None),), "infrastructure"),
    "the review did not end for the machine": ((_dropped(),), "no_verdict"),
    "an earlier invocation is marked": ((_dropped(), _saw(BEFORE)), "infrastructure"),
    "an earlier invocation ran under other limits": ((_saw(AFTER), _dropped()), "infrastructure"),
    "settings were delivered": ((_dropped(managed_drift=DELIVERED),), "infrastructure"),
    "its log says another catalog, or none": (
        (_dropped(observed_traffic=SERVED),),
        "infrastructure",
    ),
    "its stop was not confirmed": ((_dropped(observed_traffic=None),), "infrastructure"),
}


@pytest.mark.parametrize("case", STILL_HELD)
def test_a_review_without_every_condition_still_halts_the_run(tmp_path: Path, case: str) -> None:
    rig = _rig(tmp_path)
    managed, cause = STILL_HELD[case]
    _ended(rig, *managed, cause=cause)
    assert _drive(rig) == "halted"
    causes = [line["cause"] for line in _lines(rig.run_dir, "incident")]
    assert causes == ["managed_settings_changed"]
    assert len(rig.reviewer.seen) == 1  # never tried again


def test_a_mark_before_the_last_invocation_is_none_and_no_person_can_accept_its_limits(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    _ended(rig, _dropped(), _saw(None))
    loop = rig.open()
    assert outcome(loop.run) == "halted"
    loop.close()
    (incident,) = _lines(rig.run_dir, "incident")
    assert "limits" not in incident


def test_a_review_whose_end_was_not_classified_as_the_machine_s_is_held(tmp_path: Path) -> None:
    # As one whose stream something else wrote to ends: infrastructure, with no session's cause.
    rig = _rig(tmp_path)
    _ended(rig, _dropped())
    rig.reviewer.unavailable[1].session_cause = None
    assert _drive(rig) == "halted"


def test_a_verdict_given_under_no_limits_is_held_whatever_its_mark_says(tmp_path: Path) -> None:
    rig = _rig(tmp_path)
    # Past the model's own check: a result cannot carry the mark.
    marked = _result(rig, "rev-1", _saw(None)).model_copy(update={"managed": (_dropped(),)})
    rig.reviewer.results[1] = marked
    assert _drive(rig) == "halted"
    assert _lines(rig.run_dir, "review_ran") == []


def test_the_mark_stands_only_where_no_limits_arrived_and_never_on_a_verdict(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="no policy limits"):
        SessionManaged(
            observed_traffic=SEEN,
            managed_drift=None,
            policy_limits_sha256=_digest(BEFORE),
            limits_unjudged=WHY,
        )
    rig = _rig(tmp_path)
    row = json.loads(_result(rig, "rev-1", _saw(None)).model_dump_json())
    ReviewResult.model_validate_json(json.dumps(row))
    row["managed"][0]["limits_unjudged"] = WHY
    with pytest.raises(ValueError, match="gave a verdict"):
        ReviewResult.model_validate_json(json.dumps(row))


def test_only_the_last_invocation_of_a_review_the_machine_ended_is_recorded_as_unjudged(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    _ended(rig, _dropped())
    assert _drive(rig) == "done"
    (row,) = _lines(rig.run_dir, "review_unavailable")
    ReviewUnavailable.model_validate_json(json.dumps(row))
    marked = row["managed"][0]
    plain = {k: v for k, v in marked.items() if k != "limits_unjudged"}
    for forged in (
        {"cause": "no_verdict", "retry": False},
        {"managed": [marked, plain]},
    ):
        with pytest.raises(ValueError, match="last invocation"):
            ReviewUnavailable.model_validate_json(json.dumps(row | forged))


def test_a_line_without_the_mark_keeps_its_bytes() -> None:
    assert "limits_unjudged" not in _saw(None).model_dump_json()
