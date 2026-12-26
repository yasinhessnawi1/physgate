"""A record the harness wrote is read again as it was written, by any process and later version.

Three records were refused though nothing was wrong with them. A run recorded before a session's
findings came ahead of its end holds the end first, then the incident and the halt. A contract
clause can fail on a node a person's declared part alone wrote, and its ruling names the revision
of that write. And a run whose first line allows a larger plan is read by processes that set no
size of their own. What none of the three explains is refused as before.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from arbitration_runs import refusal, resequenced
from parts_bom_fixture import LINES
from test_a_change_of_policy_limits_is_resolved_on_the_record import (
    NOT_THE_RULE,
    _digest,
    _drive,
    _rig,
)
from test_a_failed_contract_is_ruled_by_clause_and_goes_to_a_person_as_one_item import ran
from test_each_part_s_choice_is_read_from_the_release_and_sourcing_skips_what_is_owned_or_made import (  # noqa: E501
    _log,
    _many,
    outcome_of,
)

from physgate.orchestrator.events import (
    ContractRuled,
    Event,
    Halted,
    Incident,
    SessionEnded,
    parse_events,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.parts import PartsChoiceError, parts_choices
from physgate.orchestrator.plan import MAX_COMPONENTS
from physgate.orchestrator.replay import replay

UNEXPLAINED = "a session ended under other policy limits"
CHANGED = NOT_THE_RULE["a restriction loosened"]


def _halted_on_other_limits(tmp_path: Path) -> tuple[list[Event], int, int, int]:
    """Today's log of a run halted on other limits, and where its three last lines stand."""
    rig = _rig(tmp_path, {1: CHANGED})
    assert _drive(rig) == "halted"
    events = read_events(tmp_path / "events.jsonl")

    def at(kind: type[Any]) -> int:
        (found,) = [i for i, e in enumerate(events) if isinstance(e, kind)]
        return found

    return events, at(SessionEnded), at(Incident), at(Halted)


def _older(tmp_path: Path) -> tuple[list[Event], list[Event]]:
    """The lines before the session's end, then the end, its incident and its halt.

    The incident as those versions wrote it: with no field that names who saw the limits.
    """
    events, end, incident, halt = _halted_on_other_limits(tmp_path)
    three = [events[end], events[incident], events[halt]]
    before = [e for e in events if e not in three]
    three[1] = events[incident].model_copy(update={"limits": None})
    return before, three


def test_a_log_with_a_session_s_end_before_its_incident_replays_to_its_halt(tmp_path: Path) -> None:
    before, three = _older(tmp_path)
    assert refusal([*before, *three]) is None
    state = replay(resequenced([*before, *three]))
    now = replay(read_events(tmp_path / "events.jsonl"))
    assert state.halted is not None and state.halted.reason == "incident"
    assert state.incident is not None and state.incident.cause == "managed_settings_changed"
    assert state.policy_baseline == now.policy_baseline != _digest(CHANGED)
    assert state.next_step() == now.next_step() and state.ledger == now.ledger
    # A process that died before the halt left it owed, and the log reads the same.
    cut = replay(resequenced([*before, *three[:2]]))
    assert cut.halt_owed()


@pytest.mark.parametrize(
    "kept",
    [
        lambda end, incident, halt: [end],
        lambda end, incident, halt: [end, halt],
        lambda end, incident, halt: [end, incident.model_copy(update={"subtask_id": None}), halt],
        lambda end, incident, halt: [end, incident.model_copy(update={"subtask_id": "s2"}), halt],
        lambda end, incident, halt: [
            end,
            incident,
            halt.model_copy(update={"reason": "disk_full"}),
        ],
    ],
    ids=["no line after", "a halt alone", "of no subtask", "of another subtask", "another halt"],
)
def test_an_end_under_other_limits_that_nothing_explains_is_still_refused(
    tmp_path: Path, kept: Callable[[Any, Any, Any], list[Event]]
) -> None:
    before, three = _older(tmp_path)
    why = refusal([*before, *kept(*three)])
    assert why is not None and UNEXPLAINED in why


def test_no_writer_writes_an_end_its_incident_does_not_come_before(tmp_path: Path) -> None:
    before, (end, _incident, _halt) = _older(tmp_path)
    state = replay(resequenced(before))
    with pytest.raises(ValueError, match=UNEXPLAINED):
        state.check(end.model_copy(update={"seq": len(before)}))


def test_a_ruling_on_a_node_only_a_declared_part_wrote_is_taken_at_that_write_s_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = read_events(ran(tmp_path, monkeypatch, fw_volts=11).run_dir / "events.jsonl")
    at = next(i for i, e in enumerate(events) if isinstance(e, ContractRuled))
    ruling = events[at]
    assert isinstance(ruling, ContractRuled)
    found = ruling.found[0]
    state = replay(events[:at])
    assert found.revision > state.base_revision
    # The node as a run that asks after parts leaves it: declared, and written by no role.
    del state.written[found.position.node_id]
    refused = "at a revision the log does not give"
    with pytest.raises(ValueError, match=refused):
        state.check(ruling)
    state.parts_landed.append((found.position.node_id, "0" * 64, found.revision))
    assert outcome_of(state.check, ruling) is None
    # Another part's write says nothing of it, and an earlier write of its own is not its last.
    state.parts_landed[-1] = ("another.node", "0" * 64, found.revision)
    with pytest.raises(ValueError, match=refused):
        state.check(ruling)
    state.parts_landed[-1] = (found.position.node_id, "0" * 64, found.revision)
    state.parts_landed.append((found.position.node_id, "1" * 64, found.revision + 1))
    with pytest.raises(ValueError, match=refused):
        state.check(ruling)


@pytest.mark.parametrize(
    ("scale", "components", "read"),
    [
        (4, MAX_COMPONENTS + 1, True),
        (4, 4 * MAX_COMPONENTS, True),
        (4, 4 * MAX_COMPONENTS + 1, False),
        (None, MAX_COMPONENTS + 1, False),
    ],
)
def test_a_release_is_held_to_the_size_its_own_run_names(
    scale: int | None, components: int, read: bool
) -> None:
    first = {**LINES[0], **({"plan_scale": scale} if scale is not None else {})}
    state = replay(parse_events(_log([first, *LINES[1:]]), log="scaled"))
    state.parts_released = _many(components).parts_released
    found = outcome_of(parts_choices, state)
    if read:
        assert not isinstance(found, Exception), found
        assert len(found) == components
    else:
        assert isinstance(found, PartsChoiceError)


def test_the_refusal_is_the_log_s_own_error(tmp_path: Path) -> None:
    before, (end, *_rest) = _older(tmp_path)
    with pytest.raises(CorruptEventLogError):
        replay(resequenced([*before, end]))
