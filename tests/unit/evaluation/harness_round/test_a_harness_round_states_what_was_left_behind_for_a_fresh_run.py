"""A harness round states what its trials' dropped decompositions spent, and nothing twice.

A decomposition the usage limit, a refused credential or the machine ended is made afresh in a new
directory, so no trial's cost holds it. Its tokens are on the ledger, and stand now on the trial's
record and, per arm, in the round's record. A run that was resumed is another matter: all its
sessions are in its own cost, so it drops nothing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from round_rig import make_rig
from test_a_harness_trial_the_machine_ended_is_given_one_more_go_and_no_more import (
    _ledger,
    _place,
    _round,
)

from physgate.evaluation.harness_round import DROPPED_SAYS, ROUND_RECORD
from physgate.evaluation.per_role.dropped import NOT_STATED


def _record(rig: Any) -> dict[str, Any]:  # noqa: ANN401 - the rig
    return dict(json.loads((_place(rig) / ROUND_RECORD).read_bytes()))


def _trial(rig: Any) -> dict[str, Any]:  # noqa: ANN401 - the rig
    (line,) = (rig.root / "out" / "visible.trials.jsonl").read_text().splitlines()
    return dict(json.loads(line))


def _said(count: int, tokens: int, not_known: int = 0) -> dict[str, int]:
    return {"count": count, "tokens": tokens, "not_known": not_known}


def test_a_decomposition_the_limit_ended_is_stated_beside_the_trial_s_own_cost(
    tmp_path: Path,
) -> None:
    (tmp_path / "clean").mkdir()
    (tmp_path / "limited").mkdir()
    clean, rig = make_rig(tmp_path / "clean"), make_rig(tmp_path / "limited")
    _round(clean, clean.driver(), [])
    _round(rig, rig.driver(fails={1: "usage_limit"}), [])
    _round(rig, rig.driver(), [], resume=True, limit_reset=True)
    assert _trial(rig)["dropped"] == _said(1, 70)
    assert _trial(rig)["cost"] == _trial(clean)["cost"] and _trial(clean)["dropped"] == _said(0, 0)
    record = _record(rig)
    assert record["dropped_spend"] == record["trials"][0]["dropped_spend"] == _said(1, 70)
    assert record["trials"][0]["harness_total"] == _record(clean)["trials"][0]["harness_total"]
    assert record["dropped_spend_says"] == DROPPED_SAYS
    assert "A resumed run's sessions are all in its own total" in DROPPED_SAYS


def test_a_decomposition_the_machine_ended_is_stated(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    _round(rig, rig.driver(fails={1: "api_error"}), [])
    (gone,) = _ledger(rig, "superseded")
    assert _trial(rig)["dropped"] == _said(1, gone["tokens"])


def test_a_run_that_was_resumed_drops_nothing(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    _round(rig, rig.driver(limited={1}), [])
    _round(rig, rig.driver(), [], resume=True, limit_reset=True)
    assert _trial(rig)["dropped"] == _record(rig)["dropped_spend"] == _said(0, 0)


def test_a_trial_s_line_written_before_is_said_not_stated() -> None:
    from physgate.evaluation.harness_round import _dropped_in

    line = {"record": {"outcome": "pass"}}
    assert _dropped_in([(None, line)]) == NOT_STATED  # type: ignore[list-item]
    said = {"record": {"dropped": _said(1, 4)}}
    assert _dropped_in([(None, said), (None, line)]) == NOT_STATED  # type: ignore[list-item]
    assert _dropped_in([(None, said), (None, said)]) == _said(2, 8)  # type: ignore[list-item]
