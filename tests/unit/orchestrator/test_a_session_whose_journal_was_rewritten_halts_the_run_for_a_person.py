"""A session after which the graph journal's older lines are changed halts the run for a person.

The sentinel compares the journal with what it held when the session started. It never puts a
rewritten one back, since the store holds the file open: it refuses every later call, and the
session is stopped. That end used to be one of the machine's own, which the loop retries: a new
session of the same attempt started on the rewritten journal. The finding is now an incident of the
kind the run already has for a journal it did not write, ``foreign_journal_line``. It is on the
record before the line that ends the session, so a process killed anywhere after the session leaves
either the incident or a session the next process reads again, and never a retry. Nothing of the
session is committed. A journal that only grew ends the session as before, and so does a sentinel
that halted for anything else.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, KilledError, Rig, plan
from test_a_change_of_policy_limits_is_resolved_on_the_record import AFTER, _drive, _lines
from test_a_change_of_policy_limits_is_resolved_on_the_record import _rig as limits_rig
from test_a_role_session_leaves_nothing_running_before_the_orchestrator_s_git import (
    Session,
    _orchestrator_dies,
    _resumed,
    _settle,
    leftovers,  # noqa: F401 - the stand-in's processes, ended with the test
)
from test_a_session_end_s_findings_are_recorded_before_its_incidents_and_a_kill_writes_the_rest import (  # noqa: E501
    LeftBehind,
    ended_session,
    kinds,
    left_behind,
    leftover,
    lines,
    outcome,
    taken_over,
)
from test_a_session_taken_up_after_its_end_finds_again_what_its_end_showed_beside_its_stream import (  # noqa: E501
    LeftOnDisk,
    _killed_after_its_end,
)

from physgate.hooks.sentinel import JOURNAL_CHANGED, NODE_MISMATCH
from physgate.hooks.state import LOG_NAME
from physgate.orchestrator.dispatch import ClaudeDispatcher
from physgate.orchestrator.events import read_events
from physgate.orchestrator.exceptions import InvocationError, RunStateError
from physgate.orchestrator.incident import record_resolution
from physgate.orchestrator.replay import replay
from physgate.orchestrator.session_watch import SessionWatch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from hook_helpers import make_store  # noqa: E402

CAUSE = "foreign_journal_line"
CANARY = "held-out canary"
#: What the first session's end showed: its sentinel halted on the journal, and it was stopped.
REWRITTEN: dict[str, Any] = {"infra": {1: "sentinel_lockout"}, "rewritten": {1}}


def _incidents(rows: list[dict[str, Any]]) -> list[tuple[str, str | None]]:
    return [(r["cause"], r["subtask_id"]) for r in rows if r["kind"] == "incident"]


def _held(rig: Rig) -> None:
    """The run is halted on an incident, and a resume starts nothing."""
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.halted is not None and state.halted.reason == "incident"
    assert not state.halt_resumable()
    before = len(rig.dispatcher.requests)
    loop = rig.open()
    try:
        with pytest.raises(RunStateError, match="halted for incident") as refused:
            loop.resume()
    finally:
        loop.close()
    assert len(rig.dispatcher.requests) == before
    # The words say what is so for this incident, whatever stands beside it: nothing lifts it.
    assert "that halt is final: no command lifts" in str(refused.value)
    assert "start a new run from the plan" in str(refused.value)
    assert "before any resume" not in str(refused.value)
    _no_command_resolves(rig.run_dir)


def _no_command_resolves(run_dir: Path) -> None:
    before = (run_dir / "events.jsonl").read_bytes()
    with pytest.raises(RunStateError, match="is resolved here"):
        record_resolution(
            run_dir, by="a", reason="b", confirm=lambda _q: "yes", notice=lambda _t: None
        )
    assert (run_dir / "events.jsonl").read_bytes() == before


# --- the loop: an incident, never a retry --------------------------------------------------------


def test_a_rewritten_journal_is_an_incident_and_no_new_session_starts(tmp_path: Path) -> None:
    rig = Rig(tmp_path, dispatcher=FakeDispatcher(**REWRITTEN), delays=(1.0,))
    loop = rig.open()
    loop.start(plan("s1", "s2"))
    said = outcome(loop.run)
    loop.close()
    rows = lines(rig)
    assert "infra_retry_scheduled" not in kinds(rows), "the session is retried on that journal"
    assert said == "halted" and len(rig.dispatcher.requests) == 1
    assert _incidents(rows) == [(CAUSE, "s1")]
    assert kinds(rows).index("incident") < kinds(rows).index("session_ended")
    assert kinds(rows)[-1] == "halted" and kinds(rows).count("halted") == 1
    assert rows[-1]["detail"] == f"{CAUSE} in s1"
    assert "merged" not in kinds(rows)
    _held(rig)


def test_the_sentence_a_person_reads_says_what_was_found_and_what_to_do_and_blames_no_one(
    tmp_path: Path,
) -> None:
    rows = lines(ended_session(tmp_path, REWRITTEN, kill=None))
    (incident,) = [r for r in rows if r["kind"] == "incident"]
    said = incident["detail"]
    assert "session sess-1" in said
    assert "earlier lines" in said and "replaced" in said
    assert "does not say what made the change" in said
    assert "start a new run from the plan" in said
    # It names no command, since none resolves this incident: the one there is refuses it.
    assert "incident resolve" not in said
    _no_command_resolves(tmp_path)


def test_a_sentinel_that_halted_for_anything_else_is_retried_as_before(tmp_path: Path) -> None:
    """The log an older version wrote of a rewritten journal is this one: it still replays."""
    dispatcher = FakeDispatcher(infra={1: "sentinel_lockout"})
    rig = Rig(tmp_path, dispatcher=dispatcher, delays=(1.0,))
    loop = rig.open()
    loop.start(plan("s1"))
    assert outcome(loop.run) != "halted"
    loop.close()
    rows = lines(rig)
    assert "infra_retry_scheduled" in kinds(rows) and len(dispatcher.requests) == 2
    assert _incidents(rows) == []
    assert replay(read_events(tmp_path / "events.jsonl")).subtasks["s1"].status == "done"


@pytest.mark.parametrize(
    ("shown", "first"),
    [
        ({"held_out": {1: CANARY}}, "held_out_read"),
        ({"tampered": {1: "a tail"}}, "trajectory_tampered"),
        ({"withheld": {1: "a second name"}}, "withheld_file_unsure"),
        ({"aborted": {1: ("toolu_a",)}}, "os_layer_aborted"),
    ],
)
def test_the_kind_of_an_incident_that_comes_first_names_the_halt(
    tmp_path: Path, shown: dict[str, Any], first: str
) -> None:
    rows = lines(ended_session(tmp_path, {**shown, "rewritten": {1}}, kill=None))
    assert [cause for cause, _ in _incidents(rows)] == [first, CAUSE]
    (halted,) = [r for r in rows if r["kind"] == "halted"]
    assert halted["detail"] == f"{first} in s1"


def test_a_change_of_limits_the_rule_would_take_is_an_incident_beside_it(tmp_path: Path) -> None:
    rig = limits_rig(tmp_path, {1: AFTER}, rewritten={1})
    assert _drive(rig) == "halted"
    assert _lines(tmp_path, "incident_resolved") == []
    assert [i["cause"] for i in _lines(tmp_path, "incident")] == ["managed_settings_changed", CAUSE]
    _held(rig)


# --- a session found at a resume -----------------------------------------------------------------


def test_a_leftover_whose_journal_was_rewritten_halts_the_run_before_any_session(
    tmp_path: Path,
) -> None:
    rig = left_behind(tmp_path, [leftover("left-1", journal_rewritten=True)], kill=None)
    rows = lines(rig)
    assert _incidents(rows) == [(CAUSE, None)]
    (incident,) = [r for r in rows if r["kind"] == "incident"]
    assert "leftover session left-1" in incident["detail"]
    assert kinds(rows)[-1] == "halted" and rows[-1]["detail"] == CAUSE
    assert rig.dispatcher.requests == []
    _held(rig)


def test_what_another_finding_of_a_leftover_names_stays_the_halt_s_cause(tmp_path: Path) -> None:
    found = [
        leftover("left-1", journal_rewritten=True),
        leftover("left-2", reaper_unverified=("make all",)),
    ]
    rows = lines(left_behind(tmp_path, found, kill=None))
    assert {cause for cause, _ in _incidents(rows)} == {CAUSE, "reaper_unverified"}
    (halted,) = [r for r in rows if r["kind"] == "halted"]
    assert halted["detail"] == "reaper_unverified"


def test_a_halt_already_on_the_record_stays_and_the_finding_is_added(tmp_path: Path) -> None:
    dispatcher = LeftBehind(tampered={1: "a tail"})
    rig = Rig(tmp_path, dispatcher=dispatcher)
    loop = rig.open()
    loop.start(plan("s1"))
    assert outcome(loop.run) == "halted"
    loop.close()
    before = lines(rig)
    dispatcher.left = [leftover("left-1", journal_rewritten=True)]
    taken_over(rig)
    rows = lines(rig)
    assert rows[: len(before)] == before
    assert [cause for cause, _ in _incidents(rows)] == ["trajectory_tampered", CAUSE]
    assert "resumed" not in kinds(rows)
    _held(rig)


def _killed_at(path: Path, nth: int) -> tuple[Rig, bool]:
    """The run killed as it is about to write its ``nth`` line after the session; if it was."""
    path.mkdir(parents=True)
    given: dict[str, Any] = {**REWRITTEN, "stream": "nothing held out here"}
    dispatcher = LeftOnDisk({"rewritten"}, exposed=False, real_dir=path, **given)
    rig = Rig(path, dispatcher=dispatcher, delays=(1.0,))
    loop = rig.open()
    loop.start(plan("s1"))
    emit, seen = loop._emit, [0]  # noqa: SLF001 - the loop's own writer

    def dying(event: Any) -> None:  # noqa: ANN401 - any line the loop writes
        if rig.dispatcher.requests and event.kind != "session_spawned":
            seen[0] += 1
            if seen[0] == nth:
                raise KilledError
        emit(event)

    loop._emit = dying  # type: ignore[method-assign]  # noqa: SLF001
    said = outcome(loop.run)
    loop.close()
    assert said in ("killed", "halted"), said
    return rig, said == "killed"


def test_a_kill_at_any_line_after_the_session_never_leads_to_a_retry(tmp_path: Path) -> None:
    for nth in range(1, 20):
        rig, killed = _killed_at(tmp_path / str(nth), nth)
        if not killed:
            break
        taken_over(rig)
        rows = lines(rig)
        where = f"killed before line {nth}: {kinds(rows)}"
        assert {cause for cause, _ in _incidents(rows)} == {CAUSE}, where
        assert kinds(rows)[-1] == "halted", where
        assert not {"resumed", "infra_retry_scheduled", "merged"} & set(kinds(rows)), where
        assert len(rig.dispatcher.requests) == 1, where
        _held(rig)
    else:
        pytest.fail("the run never came to its halt")
    # Before the incident, the lines of its tokens, its end and its halt: each was a kill's place.
    assert nth > 3


def test_a_kill_of_the_take_over_itself_finds_the_session_again(tmp_path: Path) -> None:
    rig = _killed_after_its_end(tmp_path / "run", {"rewritten"}, None)
    loop = rig.open()
    ended = rig.dispatcher.end_leftovers

    def dying() -> None:
        raise KilledError

    rig.dispatcher.end_leftovers = dying  # type: ignore[method-assign]
    assert outcome(loop.resume) == "killed"
    loop.close()
    rig.dispatcher.end_leftovers = ended  # type: ignore[method-assign]
    taken_over(rig)
    rows = lines(rig)
    assert {cause for cause, _ in _incidents(rows)} == {CAUSE}
    assert "resumed" not in kinds(rows) and len(rig.dispatcher.requests) == 1
    _held(rig)


# --- the dispatcher, under the hook layer's own sentinel -----------------------------------------


def _session(tmp_path: Path, mode: str) -> Session:
    session = Session(tmp_path, mode, pause=0.0, wall_clock_s=60.0)
    (session.store_root / "journal.jsonl").write_bytes(b'{"inert": 1}\n')
    return session


def test_a_journal_rewritten_while_a_session_ran_is_on_its_report_and_nothing_is_committed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, "journal rewritten")
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    assert report.journal_rewritten
    assert (report.end.outcome, report.end.cause) == ("infrastructure", "sentinel_lockout")
    assert report.attempt_commit is None and session.at_first_git is None


def test_a_journal_that_only_grew_ends_the_session_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, "journal grown")
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    assert not report.journal_rewritten
    assert report.end.outcome == "completed" and report.attempt_commit is not None
    assert len(report.hook_journal_appends) == 1


def test_a_journal_rewritten_after_the_session_s_last_check_is_found_at_the_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    leftovers: list[int],  # noqa: F811
) -> None:
    """The check after the stop finds it, and the command stops there: the next one records it."""
    session = _session(tmp_path, "journal after")
    dispatcher = session.dispatcher(monkeypatch)
    try:
        with pytest.raises(InvocationError, match="no git call follows"):
            dispatcher.run(session.request(), session.spawned)
    finally:
        leftovers += session.pids()
    assert session.at_first_git is None
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.journal_rewritten
    # A process stopped before the finding was on the log finds it again.
    (again,) = _resumed(session, dispatcher).stop_leftovers()
    assert again.journal_rewritten


@pytest.mark.parametrize(("mode", "found"), [("journal rewritten", True), ("journal grown", False)])
def test_a_session_whose_orchestrator_died_is_read_for_it_at_the_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, found: bool
) -> None:
    session = _session(tmp_path, mode)
    dispatcher = session.dispatcher(monkeypatch)
    _orchestrator_dies(session, dispatcher, monkeypatch)
    assert _settle((session.flags / "session-end-ran").exists, 20.0)
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.journal_rewritten is found


def _halted_on_a_node(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> tuple[Session, ClaudeDispatcher]:
    """A session whose own last check halts for a node file, and which no watch stops before."""
    session = Session(tmp_path, mode, pause=0.0, wall_clock_s=60.0)
    make_store(session.store_root)
    monkeypatch.setattr(SessionWatch, "__call__", lambda _self: None)
    return session, session.dispatcher(monkeypatch)


def test_a_journal_rewritten_after_another_halt_is_never_committed_and_is_found_at_the_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The loop judges that other halt by itself, so its session would be taken as completed."""
    session, dispatcher = _halted_on_a_node(tmp_path, monkeypatch, "node then journal")
    with pytest.raises(InvocationError, match="no git call follows"):
        dispatcher.run(session.request(), session.spawned)
    assert session.at_first_git is None
    (left,) = _resumed(session, dispatcher).stop_leftovers()
    assert left.journal_rewritten


def test_a_journal_that_grew_after_another_halt_is_judged_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, dispatcher = _halted_on_a_node(tmp_path, monkeypatch, "node then growth")
    report = dispatcher.run(session.request(), session.spawned)
    assert not report.journal_rewritten and report.node_files_halted
    assert report.end.outcome == "completed" and report.attempt_commit is not None


def test_a_session_refused_for_a_rewritten_journal_is_not_committed_where_only_that_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The finding's own line is missing, and the journal holds again what it held."""
    session = _session(tmp_path, "refused for the journal")
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    log = session.run.run_dir / "sessions" / report.session_id / "state" / LOG_NAME
    assert "journal changed" not in log.read_text()
    assert report.journal_rewritten
    assert report.attempt_commit is None and session.at_first_git is None
    assert (report.end.outcome, report.end.cause) == ("infrastructure", "sentinel_lockout")


NAMED = {"hook": "sentinel", "session": "s-1", "decision": "journal changed"}
REFUSED = {**NAMED, "decision": "refuse", "reason": JOURNAL_CHANGED.format(paths="journal.jsonl")}


@pytest.mark.parametrize(
    ("line", "found"),
    [
        (NAMED, True),
        # Its sentinel saved the halt and was stopped before the finding's line: it refuses on.
        (REFUSED, True),
        ({**NAMED, "session": "s-2"}, False),
        ({**REFUSED, "session": "s-2"}, False),
        ({**NAMED, "hook": "another"}, False),
        ({**REFUSED, "hook": "another"}, False),
        ({**NAMED, "decision": "journal append"}, False),
        ({**REFUSED, "reason": NODE_MISMATCH.format(paths="n.json")}, False),
        ({**REFUSED, "decision": "allow"}, False),
        ({k: v for k, v in REFUSED.items() if k != "reason"}, False),
    ],
)
def test_the_finding_is_the_session_s_own_sentinel_s_word(
    tmp_path: Path, line: dict[str, Any], found: bool
) -> None:
    (tmp_path / "hooks.log.jsonl").write_text(json.dumps(line) + "\n")
    assert ClaudeDispatcher._journal_rewritten(tmp_path, "s-1") is found  # noqa: SLF001
