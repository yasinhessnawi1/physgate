"""A run whose follow-ups were recorded by the earlier rule can still be resumed.

What sizing's closing pass owes the domain modules is worked out from the journal, and worked out
again on resume to hold the record to it. The rule once read an edge from the changed node as it
stood just before and after the closing pass alone, so a node that sizing stopped naming earlier
was owed nothing. It is owed now. A record written by the earlier rule is what the journal owed
under it, so the run goes on; a record that neither rule gives halts the run as before. What is
newly written always follows the rule of today.

The earlier rule is played here by taking away what only today's rule finds.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from arbitration_runs import CLOSING, entry, events_of, refusal, resume, run
from loop_fakes import Rig
from sign_off_rig import sign_every_open_item
from test_a_follow_up_after_the_closing_pass_is_recorded_and_replayed_as_the_record_owes import (
    BUS,
    DRIVER,
    LOOP,
    ended,
    follow_ups,
    kinds,
    node,
    slice_rig,
)

from physgate.orchestrator.events import Event
from physgate.orchestrator.follow_up import owed

#: The name the loop asks the rule by.
THE_LOOP_S = "physgate.orchestrator.loop.owed"
DROPPED = {"source": BUS, "target": DRIVER}
KEPT = {"source": BUS, "target": LOOP}
#: Sizing's opening pass, two domain modules, sizing again (it drops the driver), the closing pass.
PLAN = [CLOSING[0], CLOSING[1], entry("s2", "control"), entry("z1", "sizing"), CLOSING[2]]


def dropping_rig(tmp_path: Path, *, still_named: bool = True) -> Rig:
    """The bus names the driver at first, and no more when the closing pass changes its value."""
    rig = slice_rig(tmp_path, loop=True)
    after = [LOOP] if still_named else []
    rig.diff.writes |= {  # type: ignore[attr-defined]
        "z0": [node(BUS, "sizing", constrains=[DRIVER, *after])],
        "z1": [node(BUS, "sizing", constrains=after)],
        "zc": [node(BUS, "sizing", constrains=after, amps=3.0)],
    }
    return rig


def earlier_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    def before(*args: Any, **kwargs: Any) -> Mapping[str, Any]:  # noqa: ANN401 - as owed takes
        found = owed(*args, **kwargs)
        left = {
            s: tuple(e for e in edges if e.model_dump() != DROPPED) for s, edges in found.items()
        }
        return {s: edges for s, edges in left.items() if edges}

    monkeypatch.setattr(THE_LOOP_S, before)


def recorded_before(rig: Rig, kill: Callable[[list[Event]], bool] | None) -> list[Event]:
    """The record the earlier rule left, the process killed where ``kill`` says."""
    written: list[Event] = []

    def dies(line: Event) -> bool:
        if kill is not None and kill(written):
            return True
        written.append(line)
        return False

    with pytest.MonkeyPatch.context() as patched:
        earlier_rule(patched)
        assert ended(rig, how=run, plan=PLAN, kill=dies) == ("wait" if kill is None else "killed")
    return events_of(rig)


def begun(written: list[Event]) -> bool:
    return any(
        e.kind == "stage_entered"
        and e.model_dump()["subtask_id"] == "s2"
        and e.model_dump()["attempt"] == 2
        for e in written
    )


def owes(events: list[Event]) -> list[tuple[str, list[dict[str, str]]]]:
    return [(f["subtask_id"], f["owed"]) for f in follow_ups(events)]


def test_a_new_run_owes_the_dropped_edge_too(tmp_path: Path) -> None:
    rig = dropping_rig(tmp_path)
    assert ended(rig, plan=PLAN) == "wait"
    assert owes(events_of(rig)) == [("s1", [DROPPED]), ("s2", [KEPT])]


@pytest.mark.parametrize(
    "kill",
    [
        pytest.param(lambda written: bool(follow_ups(written)), id="before its attempt began"),
        pytest.param(begun, id="in its session"),
    ],
)
def test_follow_ups_recorded_by_the_earlier_rule_are_carried_on(
    tmp_path: Path, kill: Callable[[list[Event]], bool]
) -> None:
    rig = dropping_rig(tmp_path)
    assert owes(recorded_before(rig, kill)) == [("s2", [KEPT])]
    outcome = ended(rig, how=resume)
    events = events_of(rig)
    assert [e.model_dump()["detail"] for e in events if e.kind == "incident"] == []
    assert outcome == "wait"
    assert owes(events) == [("s2", [KEPT])]  # nothing is added to a round already recorded
    assert refusal(events) is None


def test_a_line_that_none_is_owed_written_by_the_earlier_rule_stands(tmp_path: Path) -> None:
    rig = dropping_rig(tmp_path, still_named=False)
    before = recorded_before(rig, None)
    assert kinds(before).count("no_follow_up_owed") == 1
    sign_every_open_item(rig.run_dir, "the margins hold")
    outcome = ended(rig, how=resume)
    events = events_of(rig)
    assert [e.model_dump()["detail"] for e in events if e.kind == "incident"] == []
    assert outcome == "done"
    assert follow_ups(events) == []


def test_a_line_that_none_is_owed_halts_where_both_rules_owe_one(tmp_path: Path) -> None:
    rig = dropping_rig(tmp_path)
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(THE_LOOP_S, lambda *args, **kwargs: {})
        assert ended(rig, plan=PLAN) == "wait"
    sign_every_open_item(rig.run_dir, "the margins hold")
    assert ended(rig, how=resume) == "halted"
    (incident,) = [e.model_dump() for e in events_of(rig) if e.kind == "incident"]
    assert incident["cause"] == "foreign_journal_line"


def test_a_follow_up_neither_rule_gives_halts_the_run(tmp_path: Path) -> None:
    rig = dropping_rig(tmp_path)
    recorded_before(rig, begun)
    path = rig.run_dir / "events.jsonl"
    lines = path.read_text().splitlines()
    (place,) = [i for i, line in enumerate(lines) if '"follow_up"' in line]
    data = json.loads(lines[place])
    data["owed"] = [{"source": BUS, "target": "control.other"}]
    lines[place] = json.dumps(data, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n")
    assert ended(rig, how=resume) == "halted"
    (incident,) = [e.model_dump() for e in events_of(rig) if e.kind == "incident"]
    assert incident["cause"] == "foreign_journal_line"
