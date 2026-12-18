"""A role session's unreconciled account never hides another finding of its end, nor a tamper.

An account the binary's totals do not bear out is one finding of a session's end among the rest.
Alone it halts as its own incident, which a person may resolve. Beside any other finding (reviewer
material read, a withheld file unsure, a placeholder refused, settings changed) the end is a
findings line naming both, whose halt is the other's: neither lone nor resolvable, so a resolve
never takes work another incident stopped. A stream something else wrote wins over its account:
the account is neither halted on nor recorded.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from unreconciled_rig import UnreconciledDispatcher, drive, rig

from physgate.orchestrator.events import (
    AccountRecorded,
    Event,
    FindingsRecorded,
    Incident,
    read_events,
)
from physgate.orchestrator.protocols import UnreconciledAccount


def _events(tmp_path: Path) -> list[Event]:
    return list(read_events(tmp_path / "events.jsonl"))


def test_an_account_beside_reviewer_material_read_halts_on_the_material(tmp_path: Path) -> None:
    dispatcher = UnreconciledDispatcher(material={1: "a canary"})
    made = rig(tmp_path, "halt", dispatcher=dispatcher)
    assert drive(made) == "halted"
    events = _events(tmp_path)
    (listed,) = [e for e in events if isinstance(e, FindingsRecorded)]
    assert [f.cause for f in listed.findings] == ["account_unreconciled", "review_material_read"]
    assert listed.halt == "review_material_read"
    causes = [e.cause for e in events if isinstance(e, Incident)]
    assert causes == ["account_unreconciled", "review_material_read"]
    # Not lone: no incident carries the figures a person's resolution is bound to.
    assert all(e.account is None for e in events if isinstance(e, Incident))


def test_an_account_alone_is_still_its_own_resolvable_incident(tmp_path: Path) -> None:
    made = rig(tmp_path, "halt")
    assert drive(made) == "halted"
    events = _events(tmp_path)
    assert not any(isinstance(e, FindingsRecorded) for e in events)
    (incident,) = [e for e in events if isinstance(e, Incident)]
    assert incident.cause == "account_unreconciled" and incident.account is not None


@pytest.mark.parametrize("mode", ["halt", "record"])
def test_a_tampered_stream_wins_over_its_account(
    tmp_path: Path, mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Under record, an account the stream explains would be recorded: taken as explained here,
    # so only the tamper can keep it off the record.
    monkeypatch.setattr(UnreconciledAccount, "explained", lambda self, **_: True)
    dispatcher = UnreconciledDispatcher(tampered={1: "a tail after the result"})
    made = rig(tmp_path, mode, dispatcher=dispatcher)
    assert drive(made) == "halted"
    events = _events(tmp_path)
    assert not any(isinstance(e, AccountRecorded) for e in events)
    assert not any(isinstance(e, FindingsRecorded) for e in events)
    (incident,) = [e for e in events if isinstance(e, Incident)]
    assert incident.cause == "trajectory_tampered"


def test_an_explained_account_with_no_tamper_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(UnreconciledAccount, "explained", lambda self, **_: True)
    made = rig(tmp_path, "record", dispatcher=UnreconciledDispatcher())
    drive(made)
    assert any(isinstance(e, AccountRecorded) for e in _events(tmp_path))
