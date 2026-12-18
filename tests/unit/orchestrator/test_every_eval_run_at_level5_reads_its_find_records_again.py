"""Every evaluation run at level 5 reads its find records again and records what it found.

After every drive, the driver reads each find record on the run branch and writes one
``finds_rechecked`` line: per part, its candidates' part numbers, ratings, price, availability,
source and date, and what changed since the last reading (this run's, or before its first, the
last of the earlier run named as the baseline). A record that changed, went, cannot be read, or
names a candidate discontinued or of unknown availability is surfaced on the line, never kept
silently. Every record, and every line, says it is the session's own research, never a supplier
quote. Nothing is written at level 4, whose log refuses such a line.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan
from sizing_restart_rig import layer
from test_a_part_s_find_record_is_held_to_its_schema_and_rechecked_each_run import _record

import physgate.orchestrator.autopilot as autopilot_module
from physgate.orchestrator.autopilot import _branch_finds, recheck_finds
from physgate.orchestrator.events import FIND_BASIS, FindsRechecked, read_events
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.find import FIND_DIR, NOT_A_QUOTE, FindRecord, recheck_records
from physgate.orchestrator.replay import replay
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")
NODE = "mech.drive_motor"


def _bytes(**change: Any) -> bytes:  # noqa: ANN401 - a candidate's own fields
    record = _record()
    record["candidates"][0].update(change)
    return json.dumps(record).encode()


def test_a_record_says_it_is_no_supplier_quote_and_one_that_does_not_is_unreadable() -> None:
    assert NOT_A_QUOTE == FIND_BASIS
    assert "not a supplier quote" in NOT_A_QUOTE
    assert FindRecord.model_fields["basis"].annotation is not None
    record = _record()
    del record["basis"]
    (reading,) = recheck_records({}, {NODE: json.dumps(record).encode()})
    assert reading.status == "unreadable" and reading.surfaced


def test_a_reading_names_what_changed_and_surfaces_it() -> None:
    (first,) = recheck_records({}, {NODE: _bytes()})
    assert first.status == "first" and not first.surfaced
    assert first.facts["GM-12-100"]["source"].startswith("the maker's datasheet")
    assert first.facts["GM-12-100"]["read_on"] == "2026-12-18"
    (same,) = recheck_records({NODE: first}, {NODE: _bytes()})
    assert same.status == "same" and not same.surfaced
    moved = _bytes(price={"value": 21.0, "currency": "EUR"}, read_on="2026-12-20")
    (changed,) = recheck_records({NODE: first}, {NODE: moved})
    assert changed.status == "changed" and changed.surfaced
    assert changed.changes == (
        "GM-12-100: price 18.5 EUR -> 21.0 EUR",
        "GM-12-100: read_on 2026-12-18 -> 2026-12-20",
    )
    (gone,) = recheck_records({NODE: first}, {})
    assert gone.status == "gone" and gone.surfaced


@pytest.mark.parametrize("availability", ["discontinued", "unknown"])
def test_a_candidate_that_cannot_be_had_is_surfaced_at_every_reading(availability: str) -> None:
    (reading,) = recheck_records({}, {NODE: _bytes(availability=availability, lead_time=None)})
    assert reading.unavailable == ("GM-12-100",) and reading.surfaced


def _rig(tmp_path: Path, *, level5: bool = True) -> Rig:
    overrides: dict[str, object] = {"os_layer": PRESENT}
    if level5:
        overrides |= {"autonomy": "level5", "queue_decisions": "act"}
    rig = Rig(
        tmp_path,
        reviewer=FakeReviewer(),
        dispatcher=FakeDispatcher(trajectories=tmp_path / "sessions"),
        config_overrides=overrides,
    )
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    loop.run()
    loop.close()
    return rig


def _readings(run_dir: Path) -> list[FindsRechecked]:
    return [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, FindsRechecked)]


def test_a_run_s_reading_is_on_its_log_once_per_branch_head_and_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _rig(tmp_path / "run")
    monkeypatch.setattr(autopilot_module, "_branch_finds", lambda _t, _c: {NODE: _bytes()})
    line = recheck_finds(rig.run_dir, tmp_path)
    assert line is not None and line.basis == FIND_BASIS
    assert [r.status for r in line.finds] == ["first"] and line.surfaced == ()
    # Read again at the same head: nothing new to write.
    assert recheck_finds(rig.run_dir, tmp_path) is None
    assert len(_readings(rig.run_dir)) == 1
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert len(state.finds_rechecked) == 1


def test_the_first_reading_of_a_run_is_held_to_the_earlier_run_s_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    earlier = _rig(tmp_path / "earlier")
    monkeypatch.setattr(autopilot_module, "_branch_finds", lambda _t, _c: {NODE: _bytes()})
    recheck_finds(earlier.run_dir, tmp_path)
    later = _rig(tmp_path / "later")
    moved = _bytes(availability="discontinued", lead_time=None)
    monkeypatch.setattr(autopilot_module, "_branch_finds", lambda _t, _c: {NODE: moved})
    line = recheck_finds(later.run_dir, tmp_path, since=earlier.run_dir)
    assert line is not None and line.since_run is not None
    (reading,) = line.finds
    assert reading.status == "changed" and reading.unavailable == ("GM-12-100",)
    assert line.surfaced == (NODE,)


def test_a_level4_log_refuses_a_reading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = _rig(tmp_path / "four", level5=False)
    monkeypatch.setattr(autopilot_module, "_branch_finds", lambda _t, _c: {NODE: _bytes()})
    with pytest.raises((CorruptEventLogError, ValueError)):
        recheck_finds(rig.run_dir, tmp_path)


def test_the_branch_s_find_records_are_read_from_its_commit(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q", "-b", "run")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (repo / FIND_DIR).mkdir(parents=True)
    (repo / FIND_DIR / f"{NODE}.json").write_bytes(_bytes())
    (repo / FIND_DIR / "notes.txt").write_text("not a record")
    git("add", "-A")
    git("commit", "-q", "-m", "finds")
    assert _branch_finds(repo, git("rev-parse", "HEAD")) == {NODE: _bytes()}


@pytest.mark.parametrize("level5", [True, False])
def test_the_driver_reads_the_finds_after_every_drive_at_level5_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, level5: bool
) -> None:
    import argparse

    from physgate.orchestrator.autopilot import Ports, autopilot

    rig = _rig(tmp_path / "run", level5=level5)
    read: list[Path] = []
    monkeypatch.setattr(
        autopilot_module, "recheck_finds", lambda run_dir, _target, _since: read.append(run_dir)
    )
    brief = tmp_path / "brief.md"
    brief.write_bytes(b"a brief\n")
    args = argparse.Namespace(
        run_dir=rig.run_dir, target=tmp_path, brief=brief, rest=[], finds_since=None
    )
    ports = Ports(store_for=lambda _c: None, caller=lambda _c: None, material=lambda _c: None)  # type: ignore[arg-type,return-value]
    assert autopilot(args, lambda _argv: 0, ports=ports) == 0
    assert read == ([rig.run_dir.resolve()] if level5 else [])


def test_a_part_released_to_be_found_with_no_record_is_surfaced_as_missing() -> None:
    (missing,) = recheck_records({}, {}, frozenset({NODE}))
    assert missing.status == "missing" and missing.surfaced
    (first,) = recheck_records({}, {NODE: _bytes()})
    (gone,) = recheck_records({NODE: first}, {}, frozenset({NODE}))
    assert gone.status == "gone"


def test_a_run_whose_released_part_has_no_record_writes_a_reading_that_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    rig = _rig(tmp_path / "run")
    monkeypatch.setattr(autopilot_module, "_branch_finds", lambda _t, _c: {})
    from physgate.orchestrator.replay import replay as real

    def with_parts(events: Any) -> Any:  # noqa: ANN401 - a replayed state
        state = real(events)
        state.parts_released = SimpleNamespace(  # type: ignore[assignment]
            components=(
                SimpleNamespace(node=NODE, choice="find"),
                SimpleNamespace(node="mech.frame", choice="have"),
            )
        )
        return state

    monkeypatch.setattr(autopilot_module, "replay", with_parts)
    line = recheck_finds(rig.run_dir, tmp_path)
    assert line is not None
    assert [(r.node, r.status) for r in line.finds] == [(NODE, "missing")]
    assert line.surfaced == (NODE,)
