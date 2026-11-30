"""A raw round under the real hooks stops on a canary in any session's stream, and marks it.

The real runner with the real raw arm as its arm, as the rows beside these run it: the real
installer (in process), the hook runtime run as processes by a stand-in client, the arm's own
check after the stop, its own scan of the stream before the redaction, its own cleanup and
record. Here the client's stream shows a protected task's canary as a tool's output, on a
visible trial and on a protected one, in a session that ends and in one whose runner is killed
before the arm wrote its record.

What the real arm leaves is what the round reads: its record's ``held_out_seen`` and the run's
held-out digests where the session ended; the mark its clearing leaves of what the stream showed
where the runner was killed. In each case the round stops ``held_out_seen``, nothing after the
session runs, and the register itself holds a line for the version, written by the round.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import harness_run, run_set, stand_in_store
from test_a_raw_round_under_the_real_hooks_trips_the_withheld_check_only_where_a_session_made_its_cause import (  # noqa: E501
    Killed,
    RealArm,
    _ledger,
    _round,
)

from physgate.evaluation.baseline.runner import BaselineError
from physgate.evaluation.per_role.arms import raw
from physgate.evaluation.tiers import exposure
from physgate.orchestrator import dispatch

SEEN = "held_out_seen"
#: Where the trial that shows the canary stands in the round's three: its visible trial, first,
#: or its held-out one, last.
AT = {"visible": 1, "held_out": 3}


def _marks(made: Any) -> list[tuple[str, str]]:  # noqa: ANN401
    lines = exposure.register_lines(made.store, "control")
    return [(x.source, x.version) for x in lines if x.kind == "exposure"]


def _made(tmp: Path) -> tuple[Any, Any, str]:
    made = stand_in_store(tmp / "made", marked=True)
    tasks = [made.tasks[tier][0] for tier in ("visible", "validation", "held_out")]
    runs = run_set(*((harness_run(tmp / "runs", task, made), 0) for task in tasks))
    # A validation task's canary: held-out material of the version, and no trial's own task's
    # where the trial is the visible one or the held-out one.
    canary = made.tasks["validation"][0].canary
    assert canary is not None
    return made, runs, canary


@pytest.mark.parametrize("tier", ["visible", "held_out"])
def test_a_session_that_ended_with_a_canary_in_its_stream_stops_the_round_and_is_marked(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch, tier: str
) -> None:
    made, runs, canary = _made(outside_tmp)
    at = AT[tier]
    arm = RealArm(outside_tmp, {}, said={at: f"tool output {canary}"})
    assert _marks(made) == []
    got, _, _ = _round(outside_tmp, monkeypatch, arm, made=made, runs=runs)
    assert isinstance(got, BaselineError), f"the round went on past a canary: {got!r}"
    assert got.context["refused_because"] == SEEN, got
    # The real arm's own record said so, and no session ran after it.
    assert arm.calls == at and len(arm.sessions) == at
    kinds = _ledger(outside_tmp)
    assert [why for kind, why in kinds if kind == "stopped"] == [SEEN]
    assert [kind for kind, _ in kinds].count("recorded") == at - 1
    assert _marks(made) == [("raw_record", made.version)], "the round wrote no mark of its own"
    assert got.context.get("version_marked") == "true", got.context
    assert canary not in str(got)


@pytest.mark.parametrize("tier", ["visible", "held_out"])
def test_a_killed_session_with_a_canary_in_its_stream_stops_the_round_and_is_marked(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch, tier: str
) -> None:
    made, runs, canary = _made(outside_tmp)
    at = AT[tier]
    arm = RealArm(outside_tmp, {}, said={at: f"tool output {canary}"})
    real_check = dispatch.check_after_stop

    def dies(*a: Any, **k: Any) -> dict[str, Any]:  # noqa: ANN401
        if arm.calls == at:
            raise Killed  # the runner dies once the session's process ended, before its record
        return real_check(*a, **k)

    monkeypatch.setattr(raw, "check_after_stop", dies)
    with pytest.raises(Killed):
        _round(outside_tmp, monkeypatch, arm, made=made, runs=runs)
    monkeypatch.setattr(raw, "check_after_stop", real_check)
    assert _marks(made) == []
    got, _, _ = _round(outside_tmp, monkeypatch, arm, made=made, runs=runs, resume=True)
    assert isinstance(got, BaselineError), f"a session that showed a canary was run again: {got!r}"
    assert got.context["refused_because"] == SEEN, got
    assert arm.calls == at, "a session ran after one that showed a canary"
    kinds = _ledger(outside_tmp)
    assert kinds[-3:] == [("started", None), ("stopped", SEEN), ("killed", None)], kinds
    assert _marks(made) == [("raw_record", made.version)], "the round wrote no mark of its own"
    assert got.context.get("version_marked") == "true", got.context
    # The stream the session left is redacted where it showed the canary; the mark does not
    # depend on reading it again.
    assert canary not in str(got)
