"""A resume carries on what a session's end had found, or had not come to, when its run stopped.

A session's end compares every path no session may write with a record the run took before the
spawn. A change nothing put back ends the command, and used to be written beside the session only:
the next resume passed its own check, ended the session as any other and started the next one on
the changed path. The resume now puts it on the run's log as an incident, and the run halts.

And a session killed on Linux leaves the sandbox's empty, read-only files at the top of its
worktree. Its own run sweeps them; where that run died too, the resume does, by what the session's
start had recorded. Otherwise the next session takes them as there before it, its commit holds
them, and the attempt is refused for files the harness's own sandbox made.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, KilledError, Rig, plan
from test_a_role_session_leaves_nothing_running_before_the_orchestrator_s_git import (
    MARKER,
    Session,
    _orchestrator_dies,
    _resumed,
    _settle,
    leftovers,  # noqa: F401 - the stand-in's processes, ended with the test
)

from physgate.orchestrator import dispatch
from physgate.orchestrator.dispatch import ClaudeDispatcher
from physgate.orchestrator.events import Halted, Incident, OsLayerChecked, SessionSpawned
from physgate.orchestrator.exceptions import InvocationError, RunStateError
from physgate.orchestrator.git import git
from physgate.orchestrator.managed import ObservedTraffic, SessionManaged
from physgate.orchestrator.merge import write_scope_violations
from physgate.orchestrator.ports import Leftover, SessionReport, SessionRequest, SpawnHook
from physgate.oslayer import placeholders
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="bubblewrap", claude_version="2.1.301")
LEFT = (".bashrc", ".profile", "HEAD", "config")


class Layered(Session):
    """The stand-in session, spawned under the OS layer as the run's log records it."""

    def spawned(self, session_id: str, pid: int, started: str) -> None:
        loop = Rig(self.run.run_dir).open()
        try:
            if not loop.record.log.events:
                loop.start(plan("s1"))
            loop.record.emit(
                OsLayerChecked(**loop.record.envelope(), state=PRESENT, as_recorded=None)
            )
            loop._spawned(session_id, pid, started)
        finally:
            loop.close()


def _session_dir(session: Session) -> Path:
    (found,) = (p for p in (session.run.run_dir / "sessions").glob("*") if p.is_dir())
    return found


# --- a protected path its own run found changed --------------------------------------------------


@pytest.mark.parametrize(("mode", "name"), [("halted", MARKER), ("forget", "kept.txt")])
def test_a_protected_path_a_session_s_end_found_changed_is_a_finding_of_the_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
    mode: str,
    name: str,
) -> None:
    session = Session(tmp_path, mode, pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    try:
        with pytest.raises(InvocationError, match="no git call follows"):
            dispatcher.run(session.request(), session.spawned)
    finally:
        leftovers += session.pids()
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.protected_changed is not None and str(session.root / name) in left.protected_changed
    # A process stopped before the finding was on the log finds it again.
    (again,) = _resumed(session, dispatcher).stop_leftovers()
    assert again.protected_changed == left.protected_changed


def test_a_resume_refused_for_another_reason_keeps_what_the_session_s_end_found(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
) -> None:
    session = Session(tmp_path, "forget", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    try:
        with pytest.raises(InvocationError):
            dispatcher.run(session.request(), session.spawned)
    finally:
        leftovers += session.pids()
    with monkeypatch.context() as unconfirmed:
        unconfirmed.setattr(
            "physgate.orchestrator.dispatch.still_running", lambda *a, **kw: "unconfirmed here"
        )
        with pytest.raises(InvocationError, match="the resume goes no further"):
            _resumed(session, dispatcher).stop_leftovers()
    record = _session_dir(session) / "process.json"
    spawned = record.read_text()
    record.write_text(json.dumps({**json.loads(spawned), "started": "another time"}))
    with pytest.raises(InvocationError, match="not the one its orchestrator spawned"):
        _resumed(session, dispatcher).stop_leftovers()
    record.write_text(spawned)
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.protected_changed is not None and "kept.txt" in left.protected_changed


@pytest.mark.parametrize(
    ("held", "says"),
    [
        ({"held_record_names": ["events.jsonl (a name of it)"]}, "events.jsonl (a name of it)"),
        ({"protected_unread": "a root could not be read"}, "a root could not be read"),
        ("not a record", "cannot be read"),
        ({"protected_changed": [], "held_record_names": [], "protected_unread": None}, None),
        (None, None),
    ],
)
def test_what_the_refused_end_recorded_is_read_by_its_kind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
    held: Any,  # noqa: ANN401 - what stands on disk
    says: str | None,
) -> None:
    session = Session(tmp_path, "plain", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    _orchestrator_dies(session, dispatcher, monkeypatch)
    assert _settle((session.flags / "session-end-ran").exists, 20.0)
    if held is not None:
        text = held if isinstance(held, str) else json.dumps(held)
        (_session_dir(session) / "after_stop.json").write_text(text)
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    if says is None:
        assert left.protected_changed is None
    else:
        assert left.protected_changed is not None and says in left.protected_changed


class _Left(FakeDispatcher):
    """A dispatcher whose resume finds one session with ``shown``."""

    shown: dict[str, Any] = {}  # noqa: RUF012 - set by the test

    def stop_leftovers(self) -> list[Leftover]:
        if not self.requests:
            return []
        return [Leftover(session_id="sess-1", pid=1, killed=0, stopped=False, **self.shown)]

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        assert on_spawn is not None
        on_spawn(f"sess-{len(self.requests) + 1}", 1, "then")
        return super().run(request, on_spawn)


@pytest.mark.parametrize(
    ("shown", "cause"),
    [
        ({"protected_changed": "a path no session may write changed: /x"}, "run_records_changed"),
        ({"placeholders_refused": "HEAD: not empty"}, "placeholder_refused"),
    ],
)
def test_the_loop_halts_on_what_the_resume_carries_and_starts_no_session(
    tmp_path: Path, shown: dict[str, Any], cause: str
) -> None:
    dispatcher = _Left(kill_on=1)
    dispatcher.shown = shown
    rig = Rig(tmp_path, dispatcher=dispatcher)
    loop = rig.open()
    loop.start(plan("s1"))
    with pytest.raises(KilledError):
        loop.run()
    loop.close()
    loop = rig.open()
    with pytest.raises(RunStateError, match="halted for incident"):
        loop.resume()
    events = loop.log.events
    loop.close()
    (incident,) = [e for e in events if isinstance(e, Incident)]
    assert incident.cause == cause and next(iter(shown.values())) in incident.detail
    assert [e.reason for e in events if isinstance(e, Halted)] == ["incident"]
    assert len([e for e in events if isinstance(e, SessionSpawned)]) == 1


# --- the conditions its own end saw ---------------------------------------------------------------

SEEN = ObservedTraffic(
    served_catalog="off", served_catalog_reason="not_first_party", feature_flags="off"
)
SYSTEM = "the system managed path /etc/managed-settings.json changed"


@pytest.mark.parametrize("changed", [None, SYSTEM], ids=["nothing changed", "a system file"])
def test_the_conditions_a_session_ran_under_are_kept_apart_from_it_and_read_at_the_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
    changed: str | None,
) -> None:
    session = Session(tmp_path, "plain", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    with monkeypatch.context() as at_its_end:
        # What only the process that ran the session could see.
        at_its_end.setattr(dispatch, "settle_debug_log", lambda *_a, **_kw: SEEN)
        at_its_end.setattr(dispatch, "drift", lambda *_args: changed)
        report = dispatcher.run(session.request(), session.spawned)
    assert (report.observed_traffic, report.managed_drift) == (SEEN, changed)
    kept = SessionManaged(observed_traffic=SEEN, managed_drift=changed, policy_limits_sha256=None)
    # Nothing in the session's own directory says it: the session could have written there.
    for path in _session_dir(session).rglob("*.json"):
        assert "served_catalog" not in path.read_text(), path
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.conditions == kept and left.managed_drift == changed


# --- the sandbox's placeholders ------------------------------------------------------------------


def _killed_with_its_run(
    session: Session, monkeypatch: pytest.MonkeyPatch, files: tuple[str, ...]
) -> tuple[ClaudeDispatcher, Path]:
    """The run and its session died, and the sandbox's files stand in the worktree."""
    monkeypatch.setattr(ClaudeDispatcher, "_layer_on", lambda _self: True)
    # The stand-in has no real sandbox, so where the test's own folder lies is no matter.
    monkeypatch.setattr(dispatch, "placement_refusal", lambda *_args: None)
    dispatcher = session.dispatcher(monkeypatch)
    _orchestrator_dies(session, dispatcher, monkeypatch)
    worktree = session.run.subtask_worktree("s1", 0)
    assert _settle((worktree / "modules" / "power" / "a.py").exists, 20.0)
    for name in files:
        (worktree / name).write_text("")
        (worktree / name).chmod(0o444)
    return dispatcher, worktree


def test_a_resume_sweeps_the_placeholders_and_the_next_attempt_is_in_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
) -> None:
    session = Layered(tmp_path, "plain", pause=20.0, wall_clock_s=60.0)
    dispatcher, worktree = _killed_with_its_run(session, monkeypatch, LEFT)
    resumed = _resumed(session, dispatcher)
    (left,) = resumed.stop_leftovers()
    assert left.stopped and left.placeholders_refused is None
    assert [name for name in LEFT if (worktree / name).exists()] == []
    swept = json.loads((_session_dir(session) / "sandbox_placeholders_at_resume.json").read_text())
    assert sorted(swept["removed"]) == sorted(LEFT)
    resumed.end_leftovers()
    session.binary.write_text(session.binary.read_text().replace("PAUSE = 20.0", "PAUSE = 0.0"))
    report = resumed.run(session.request(), session.spawned)
    assert report.attempt_commit is not None and report.placeholders_refused is None
    base = git(session.run.repo, "rev-parse", session.run.run_branch).strip()
    outside = write_scope_violations(session.run.repo, base, report.attempt_commit, "modules/power")
    assert outside == []


def test_what_is_no_placeholder_is_left_and_named_at_every_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
) -> None:
    session = Layered(tmp_path, "plain", pause=20.0, wall_clock_s=60.0)
    dispatcher, worktree = _killed_with_its_run(session, monkeypatch, ("HEAD",))
    (worktree / "config").write_text("a session's own words\n")
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.placeholders_refused == "config: not empty"
    assert (worktree / "config").read_text() == "a session's own words\n"
    # A process stopped before the finding was on the log reads the sweep already made.
    (again,) = _resumed(session, dispatcher).stop_leftovers()
    assert again.placeholders_refused == "config: not empty"


def test_a_file_that_stood_there_before_the_session_is_not_swept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
) -> None:
    session = Layered(tmp_path, "plain", pause=20.0, wall_clock_s=60.0)
    worktree = session.run.open_subtask("s1")
    (worktree / ".zshrc").write_text("")
    (worktree / ".zshrc").chmod(0o444)
    dispatcher, _ = _killed_with_its_run(session, monkeypatch, ("HEAD",))
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.placeholders_refused is None
    assert (worktree / ".zshrc").exists() and not (worktree / "HEAD").exists()


@pytest.mark.parametrize(
    "record",
    ["{", "[]", '{"worktree_name": "s1"}', "../x", "_integration"],
)
def test_a_start_s_record_that_is_not_one_is_a_finding_and_sweeps_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
    record: str,
) -> None:
    session = Layered(tmp_path, "plain", pause=20.0, wall_clock_s=60.0)
    dispatcher, worktree = _killed_with_its_run(session, monkeypatch, ("HEAD",))
    kept = _session_dir(session) / "sandbox_placeholders_before.json"
    if record[0] in "{[":
        kept.write_text(record)
    else:
        kept.write_text(json.dumps({**json.loads(kept.read_text()), "worktree_name": record}))
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.placeholders_refused is not None
    assert "what stood in the worktree before" in left.placeholders_refused
    assert (worktree / "HEAD").exists()


@pytest.mark.parametrize("why", ["no layer on the log", "no record of the start"])
def test_a_session_with_no_layer_or_from_before_the_record_is_left_as_it_was(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
    why: str,
) -> None:
    kind = Session if why == "no layer on the log" else Layered
    session = kind(tmp_path, "plain", pause=20.0, wall_clock_s=60.0)
    dispatcher, worktree = _killed_with_its_run(session, monkeypatch, ("HEAD",))
    if kind is Layered:
        (_session_dir(session) / "sandbox_placeholders_before.json").unlink()
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.placeholders_refused is None
    assert (worktree / "HEAD").exists()


def test_a_snapshot_reads_back_as_it_was_written(tmp_path: Path) -> None:
    (tmp_path / ".claude").mkdir()
    (tmp_path / "HEAD").write_text("")
    before = placeholders.snapshot(str(tmp_path), absent=("a/b",))
    assert before.present == {"HEAD"} and before.absent == ("a/b",)
    assert (
        placeholders.from_record(json.loads(json.dumps(placeholders.to_record(before)))) == before
    )
