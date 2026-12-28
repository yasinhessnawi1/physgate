"""The report states, beside each arm's own cost, what its dropped sessions spent.

A session the usage limit, a refused credential or a machine fault ended is run again as if it had
not run, so no cost holds it. Its tokens stand in a table of their own beside the arm's own, in
words where they are not known (a killed session) or not stated (a record written before), and
never as a zero that says nothing was spent. No other figure of the report moves.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError
from report_fixtures import design, trials

from physgate.evaluation.per_role.dropped import NOT_KNOWN, NOT_STATED, Dropped, dropped_of, summed
from physgate.evaluation.per_role.report import (
    DROPPED_WORDS,
    TrialRecord,
    parse_design,
    parse_trials,
    render,
)

HEAD = "| Arm | Tokens in the cost above | Dropped | Tokens of the dropped |"


def _said(count: int, tokens: int, not_known: int = 0) -> dict[str, int]:
    return {"count": count, "tokens": tokens, "not_known": not_known}


def _render(records: list[dict[str, Any]]) -> str:
    return render(
        parse_design(json.dumps(design()).encode()), parse_trials(json.dumps(r) for r in records)
    )


def _rows(text: str) -> dict[str, list[str]]:
    """The first suite's rows of the table, by arm."""
    table = text.split(HEAD, 1)[1].split("\n\n", 1)[0].splitlines()[2:]
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in table]
    return {row[0]: row[1:] for row in cells}


def _with(said: dict[str, Any]) -> list[dict[str, Any]]:
    """Every record of the first suite, its arm's trials stating ``said[arm]`` in turn."""
    records = trials()
    for arm, every in said.items():
        mine = [r for r in records if r["suite"] == "control_visible" and r["arm"] == arm]
        for record, one in zip(mine, every, strict=True):
            if one is not None:
                record["dropped"] = one
    return records


def test_each_arm_s_dropped_tokens_stand_beside_its_own_and_change_no_other_figure() -> None:
    none = _said(0, 0)
    records = _with(
        {
            "raw": [_said(1, 400), none, _said(2, 50), none, none, none],
            "harness": [_said(1, 70), *[none] * 5],
            "observe": [none] * 6,
        }
    )
    text = _render(records)
    rows = _rows(text)
    own = sum(
        r["cost"]["tokens"]
        for r in records
        if r["suite"] == "control_visible" and r["arm"] == "raw"
    )
    assert rows["raw agent"] == [str(own), "3", "450"]
    assert [rows[a][1:] for a in rows if a != "raw agent"] == [["1", "70"], ["0", "0"]]
    # Every line but the table's own is the one a report of the same trials gives without it.
    silent = _render(trials())
    rows_of = {line for line in text.splitlines() if line not in silent.splitlines()}
    assert len(rows_of) == 3 and all(line.startswith("| ") for line in rows_of)


def test_a_killed_session_s_tokens_are_not_known_and_never_zero() -> None:
    none = _said(0, 0)
    alone = _rows(_render(_with({"raw": [_said(1, 0, 1), *[none] * 5]})))["raw agent"]
    assert alone[1:] == ["1", NOT_KNOWN]
    beside = _rows(_render(_with({"raw": [_said(2, 30, 1), *[none] * 5]})))["raw agent"]
    assert beside[1:] == ["2", f"30, and {NOT_KNOWN} for 1 of them"]


def test_a_record_written_before_says_not_stated_and_never_zero() -> None:
    for row in _rows(_render(trials())).values():
        assert row[1:] == [NOT_STATED, NOT_STATED]
    some = _rows(_render(_with({"raw": [_said(1, 5), *[None] * 5]})))["raw agent"]
    assert some[1:] == [f"1 ({NOT_STATED} for 5 trials)", f"5 ({NOT_STATED} for 5 trials)"]


def test_the_report_says_that_a_resumed_harness_run_counts_its_sessions_already() -> None:
    text = _render(trials())
    assert text.count(DROPPED_WORDS) == len(design()["suites"])
    assert "already counts all its sessions in its cost" in DROPPED_WORDS


def test_a_record_that_says_nothing_keeps_its_bytes() -> None:
    record = TrialRecord.model_validate_json(json.dumps(trials()[0]))
    assert record.dropped is None and "dropped" not in json.loads(record.model_dump_json())


def test_only_a_count_is_a_figure() -> None:
    assert dropped_of([5, None, "unread", True, 2]) == Dropped(count=5, tokens=7, not_known=3)
    assert dropped_of([]) == Dropped(count=0, tokens=0, not_known=0)
    assert summed([dropped_of([1]), None]) is None
    for bad in (_said(1, 0, 2), _said(1, 9, 1), _said(0, 3)):
        with pytest.raises(ValidationError):
            Dropped.model_validate(bad)
