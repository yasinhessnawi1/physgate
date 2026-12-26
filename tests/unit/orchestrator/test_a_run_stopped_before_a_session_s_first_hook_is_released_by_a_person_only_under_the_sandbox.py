"""A run stopped in a session's first seconds: its credential goes, and a person may release it.

The harness records a session's process before the session runs, and the session's first hook
writes the record a resume compares with. A run stopped between the two leaves no such record, and
every resume used to refuse, for good, with the session's credential files still on disk. Now:

- the credential files are removed before any refusal of the leftovers' stop, whatever refuses. A
  session that still runs keeps its own, and where no one can say what runs none is removed;
- under the OS layer, with the stop confirmed, the stream empty and the hook log holding nothing,
  the resume records an incident of its own (``start_unrecorded``) and halts. A person at a
  terminal resolves it, and the attempt starts again with a new session;
- where any one of these is missing the resume refuses as it did. A session that removed its own
  record leaves the same gap, so without the sandbox nothing tells the two apart.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, KilledError, Rig, plan
from test_a_change_of_policy_limits_is_resolved_on_the_record import _lines, _refused, _resolve
from test_a_session_end_s_findings_are_recorded_before_its_incidents_and_a_kill_writes_the_rest import (  # noqa: E501
    dies_at,
    outcome,
)
from test_a_session_s_findings_are_on_the_record_before_it_is_ended import STARTED, _real

from physgate.hooks.state import LOG_NAME
from physgate.orchestrator import dispatch
from physgate.orchestrator.events import (
    CredentialReplaced,
    Incident,
    IncidentResolved,
    OsLayerChecked,
    Resumed,
    read_events,
    start_unrecorded_words,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, InvocationError, RunStateError
from physgate.orchestrator.ports import (
    Leftover,
    RemovesLeftCredentials,
    SessionReport,
    SessionRequest,
    SpawnHook,
)
from physgate.orchestrator.processes import ProcessTableError, started_at
from physgate.orchestrator.replay import replay
from physgate.oslayer.probe import Absent, Present

PRESENT = Present(mechanism="bubblewrap", claude_version="2.1.301")
ABSENT = Absent(reason="no sandbox here")
#: No real secret: what a session's credential files hold here.
MADE_UP = "made-up-for-this-test"
#: Every file a credential is put in, by either mode, in the session's own directory.
CREDENTIAL_FILES = ("state/key", "state/key-helper.sh", "config/.credentials.json")
#: Its own id: whether a session still runs is read from every process of the machine by its id
#: alone, and another worker's row may run one of a plainer name.
SID = f"first-{uuid.uuid4()}"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _spawned_dir(run_dir: Path, sid: str = SID) -> Path:
    """A session's directory as its orchestrator leaves it before the session's first hook."""
    sdir = run_dir / "sessions" / sid
    record = {"pid": 999_999, "started": STARTED, "session_id": sid}
    _write(sdir / "process.json", json.dumps(record))
    _write(sdir / "stdout.jsonl", "")
    for name in CREDENTIAL_FILES:
        _write(sdir / name, MADE_UP)
    return sdir


@dataclass
class StoppedAtFirst(FakeDispatcher):
    """The first session's process is recorded, and the orchestrator dies before its first hook."""

    run_dir: Path = Path()

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        if self.requests:
            return super().run(request, on_spawn)
        self.requests.append(request)
        assert on_spawn is not None
        on_spawn(SID, 999_999, STARTED)
        _spawned_dir(self.run_dir)
        raise KilledError

    def stop_leftovers(self) -> list[Leftover]:
        self._held = _real(self.run_dir)
        return self._held.stop_leftovers()

    def end_leftovers(self) -> None:
        self._held.end_leftovers()

    def remove_left_credentials(self) -> list[str]:
        return _real(self.run_dir).remove_left_credentials()


def _stopped(tmp_path: Path, layer: Present | Absent | None = PRESENT) -> Rig:
    """A run stopped after its first session's process record and before its first hook."""
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    rig = Rig(run_dir, dispatcher=StoppedAtFirst(run_dir=run_dir))
    loop = rig.open()
    loop.start(plan("s1"))
    if layer is not None:
        loop.record.emit(OsLayerChecked(**loop.record.envelope(), state=layer, as_recorded=None))
    assert outcome(loop.run) == "killed"
    loop.close()
    return rig


def _resumed(rig: Rig) -> str:
    loop = rig.open()
    said = outcome(loop.resume)
    loop.close()
    return said


def _left(rig: Rig, sid: str = SID) -> list[str]:
    sdir = rig.run_dir / "sessions" / sid
    return [name for name in CREDENTIAL_FILES if (sdir / name).exists()]


# --- the credential files, before any refusal ----------------------------------------------------


def _forged_process(sdir: Path) -> None:
    _write(sdir / "process.json", json.dumps({"pid": 1, "started": STARTED, "session_id": SID}))


def _unread_log(sdir: Path) -> None:
    with (sdir.parent.parent / "events.jsonl").open("a") as log:
        log.write("not an event\n")


def _nothing(sdir: Path) -> None:
    del sdir


@pytest.mark.parametrize("given", [_nothing, _forged_process, _unread_log])
def test_the_credential_files_are_gone_whatever_the_stop_of_the_leftovers_refuses(
    tmp_path: Path,
    given: Any,  # noqa: ANN401 - one change to the session's directory
) -> None:
    rig = _stopped(tmp_path, ABSENT)
    given(rig.run_dir / "sessions" / SID)
    assert _left(rig) == list(CREDENTIAL_FILES)
    with pytest.raises(InvocationError):
        _real(rig.run_dir).stop_leftovers()
    assert _left(rig) == []


def test_the_credential_files_are_gone_where_the_stop_is_not_confirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _stopped(tmp_path)
    monkeypatch.setattr(dispatch, "still_running", lambda *a: "still running after the stop: [1]")
    with pytest.raises(InvocationError, match="the resume goes no further"):
        _real(rig.run_dir).stop_leftovers()
    assert _left(rig) == []


def test_a_credential_that_cannot_be_removed_is_named_beside_the_refusal_it_does_not_hide(
    tmp_path: Path,
) -> None:
    rig = _stopped(tmp_path, ABSENT)
    sdir = rig.run_dir / "sessions" / SID
    moved = tmp_path / "moved"
    (sdir / "config").rename(moved)
    (sdir / "config").symlink_to(moved)
    with pytest.raises(InvocationError, match="the resume goes no further") as refused:
        _real(rig.run_dir).stop_leftovers()
    assert refused.value.context.get("credentials_left") == SID
    # The other files of the session are gone, and nothing was removed through the link.
    assert not (sdir / "state" / "key").exists()
    assert (moved / ".credentials.json").exists()


Running = Callable[..., subprocess.Popen[bytes]]


@pytest.fixture
def running() -> Iterator[Running]:
    """Start a process that runs as a session, by the id on its command line, till the test ends."""
    started: list[subprocess.Popen[bytes]] = []

    def start(sid: str, flag: str = "--session-id") -> subprocess.Popen[bytes]:
        argv = [sys.executable, "-c", "import time; time.sleep(600)", flag, sid]
        process = subprocess.Popen(argv, start_new_session=True)
        started.append(process)
        # Reaped as it ends, as a dead orchestrator's child is by the system.
        threading.Thread(target=process.wait, daemon=True).start()
        return process

    yield start
    for process in started:
        process.kill()
        process.wait()


def test_a_refused_stop_removes_the_files_of_what_it_stopped_and_not_of_what_still_runs(
    tmp_path: Path, running: Running
) -> None:
    rig = _stopped(tmp_path, ABSENT)
    # In the order the stop takes them: the first is stopped and refuses, the second is not reached.
    first, second = f"a-{uuid.uuid4()}", f"b-{uuid.uuid4()}"
    processes = {sid: running(sid) for sid in (first, second)}
    loop = rig.open()
    for sid, process in processes.items():
        start = started_at(process.pid)
        assert start is not None
        loop._spawned(sid, process.pid, start)  # noqa: SLF001 - the loop's own writer
        record = {"pid": process.pid, "started": start, "session_id": sid}
        _write(_spawned_dir(rig.run_dir, sid) / "process.json", json.dumps(record))
    loop.close()
    with pytest.raises(InvocationError, match="the resume goes no further") as refused:
        _real(rig.run_dir).stop_leftovers()
    assert processes[first].wait(timeout=30) != 0
    assert processes[second].poll() is None
    assert _left(rig, first) == [] and _left(rig, SID) == []
    assert _left(rig, second) == list(CREDENTIAL_FILES)
    # Files that stay are said, not passed over.
    assert refused.value.context.get("credentials_left") == second


def test_a_review_that_still_runs_keeps_its_files_by_its_own_id(
    tmp_path: Path, running: Running
) -> None:
    rig = _stopped(tmp_path, ABSENT)
    here, gone = str(uuid.uuid4()), str(uuid.uuid4())
    for sid in (here, gone):
        sdir = rig.run_dir.parent / "no-review-root" / sid / "session"
        _write(sdir / "owner.json", json.dumps({"run_id": "run-1"}))
        for name in CREDENTIAL_FILES:
            _write(sdir / name, MADE_UP)
    # A review resumed to repair its verdict names its id after the other flag.
    running(here, "--resume")
    assert _real(rig.run_dir).remove_left_credentials() == [here]
    root = rig.run_dir.parent / "no-review-root"
    kept = {sid: (root / sid / "session" / "state/key").exists() for sid in (here, gone)}
    assert kept == {here: True, gone: False}


def test_nothing_is_removed_where_no_one_can_say_what_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _stopped(tmp_path, ABSENT)
    _unread_log(rig.run_dir / "sessions" / SID)

    def unlisted() -> frozenset[str]:
        raise ProcessTableError("no listing")

    monkeypatch.setattr(dispatch, "running_session_ids", unlisted)
    with pytest.raises(InvocationError, match="event log could not be read") as refused:
        _real(rig.run_dir).stop_leftovers()
    assert _left(rig) == list(CREDENTIAL_FILES)
    assert refused.value.context.get("credentials_left") == SID


# --- the release, by a person, under the sandbox -------------------------------------------------


def _baseline_apart(rig: Rig) -> None:
    """The part of the session's record its first hook writes first, out of the session's reach."""
    _write(rig.run_dir / "sentinel-apart" / f"{SID}.json", "{}")


def _halts(rig: Rig) -> None:
    """A resume records what it found, halts, and says a person is asked first."""
    assert "a person resolves that before any resume" in _resumed(rig)
    assert len(_lines(rig.run_dir, "halted")) == 1


def _halted(tmp_path: Path) -> Rig:
    rig = _stopped(tmp_path)
    _halts(rig)
    return rig


def test_a_stop_before_the_first_hook_is_an_incident_a_person_resolves_and_the_attempt_starts_again(
    tmp_path: Path,
) -> None:
    rig = _halted(tmp_path)
    (incident,) = _lines(rig.run_dir, "incident")
    assert (incident["cause"], incident["subtask_id"]) == ("start_unrecorded", None)
    assert incident["detail"] == start_unrecorded_words(SID)
    assert _left(rig) == []
    # The harness does not go on by itself, however often it is asked.
    _halts(rig)
    baseline = _state(rig).policy_baseline
    resolved, shown = _resolve(rig.run_dir)
    assert resolved.cause == "start_unrecorded" and not resolved.rule
    assert resolved.old_sha256 == resolved.new_sha256 == baseline
    said = "\n".join(shown)
    assert SID in said and "starts again" in said
    # What the harness cannot know is said, not left to be guessed.
    assert "removed its own record" in said and "policy limits" not in said
    assert _resumed(rig) == "done"
    events = read_events(rig.run_dir / "events.jsonl")
    assert [e.point for e in events if isinstance(e, Resumed)] == ["resolve"]
    assert [e["session_id"] for e in _lines(rig.run_dir, "session_ended")] == ["sess-2"]
    assert replay(events).policy_baseline == baseline


def _stream_holds_a_line(rig: Rig) -> None:
    _write(rig.run_dir / "sessions" / SID / "stdout.jsonl", "{}\n")


def _stream_gone(rig: Rig) -> None:
    (rig.run_dir / "sessions" / SID / "stdout.jsonl").unlink()


def _hook_log_holds_a_record(rig: Rig) -> None:
    record = json.dumps({"decision": "allow", "session": SID})
    _write(rig.run_dir / "sessions" / SID / "state" / LOG_NAME, record + "\n")


def _hook_log_unread(rig: Rig) -> None:
    _write(rig.run_dir / "sessions" / SID / "state" / LOG_NAME, "not a record\n")


def _hook_log_a_dangling_link(rig: Rig) -> None:
    log = rig.run_dir / "sessions" / SID / "state" / LOG_NAME
    log.symlink_to(rig.run_dir / "nowhere")


def _ended_already(rig: Rig) -> None:
    _write(rig.run_dir / "sessions" / SID / "ended.json", "{}")


#: One condition gone, by what the run's files then hold.
NOT_RELEASED = {
    "the stream holds a line": _stream_holds_a_line,
    "the stream is gone": _stream_gone,
    "the hook log holds a record": _hook_log_holds_a_record,
    "the hook log cannot be read": _hook_log_unread,
    "the hook log is a link to nothing": _hook_log_a_dangling_link,
    "the first hook's record was written, and is gone": _baseline_apart,
    "the session has an end record": _ended_already,
}


@pytest.mark.parametrize("case", NOT_RELEASED)
def test_without_every_condition_every_resume_refuses_and_nothing_can_be_released(
    tmp_path: Path, case: str
) -> None:
    rig = _stopped(tmp_path)
    NOT_RELEASED[case](rig)
    for _ in range(2):
        assert "the resume goes no further" in _resumed(rig)
    assert _lines(rig.run_dir, "incident") == []
    assert _left(rig) == []
    with pytest.raises(RunStateError, match="only a run halted on one"):
        _resolve(rig.run_dir)


@pytest.mark.parametrize("layer", [ABSENT, None], ids=["absent", "not-recorded"])
def test_outside_the_sandbox_it_is_refused_in_true_words(
    tmp_path: Path, layer: Absent | None
) -> None:
    rig = _stopped(tmp_path, layer)
    said = _resumed(rig)
    assert "the resume goes no further" in said
    assert "stopped before that hook, or the record was removed" in said
    assert _lines(rig.run_dir, "incident") == []
    # A later process under the sandbox does not make the session one that ran under it.
    loop = rig.open()
    loop.record.emit(OsLayerChecked(**loop.record.envelope(), state=PRESENT, as_recorded=None))
    loop.close()
    assert "the resume goes no further" in _resumed(rig)
    with pytest.raises(InvocationError) as refused:
        _real(rig.run_dir).stop_leftovers()
    assert "sandbox" in refused.value.context["not_released"]


def test_a_stop_that_is_not_confirmed_is_refused_and_can_be_released_once_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _stopped(tmp_path)
    with monkeypatch.context() as patched:
        patched.setattr(dispatch, "still_running", lambda *a: "still running after the stop: [1]")
        assert "the resume goes no further" in _resumed(rig)
        assert _lines(rig.run_dir, "incident") == []
    _halts(rig)


def test_beside_another_finding_it_is_final(tmp_path: Path) -> None:
    rig = _stopped(tmp_path)
    # What the session's own end is kept to have found of a protected path.
    kept = {"protected_changed": ["store/journal.jsonl"]}
    _write(rig.run_dir / "sessions" / SID / "after_stop.json", json.dumps(kept))
    _halts(rig)
    causes = [line["cause"] for line in _lines(rig.run_dir, "incident")]
    assert len(causes) == 2 and causes[-1] == "start_unrecorded"
    _refused(rig.run_dir, "only a run halted on one")


@pytest.mark.parametrize(
    "later",
    [_stream_holds_a_line, _stream_gone, _hook_log_holds_a_record, _baseline_apart],
)
def test_the_command_looks_again_and_refuses_what_no_longer_holds(
    tmp_path: Path,
    later: Any,  # noqa: ANN401 - one change to the session's files
) -> None:
    rig = _halted(tmp_path)
    later(rig)
    _refused(rig.run_dir, "no longer what its incident says")


def test_the_command_records_nothing_unless_the_person_types_yes(tmp_path: Path) -> None:
    rig = _halted(tmp_path)
    _refused(rig.run_dir, "not confirmed", "y")


# --- the record ----------------------------------------------------------------------------------


def _state(rig: Rig) -> Any:  # noqa: ANN401 - the replayed run's state
    return replay(read_events(rig.run_dir / "events.jsonl"))


def test_the_replay_takes_a_release_only_of_its_own_incident_and_under_the_sandbox(
    tmp_path: Path,
) -> None:
    rig = _halted(tmp_path)
    _resolve(rig.run_dir)
    events: list[Any] = list(read_events(rig.run_dir / "events.jsonl"))
    *head, resolved = events
    assert isinstance(resolved, IncidentResolved)
    replay([*head, resolved])
    at = next(i for i, e in enumerate(head) if isinstance(e, Incident))
    layer = next(i for i, e in enumerate(head) if isinstance(e, OsLayerChecked))
    limits = {"cause": "managed_settings_changed", "new_sha256": "a" * 64}
    refused = [
        [*head, resolved.model_copy(update={"session_id": "sess-9"})],
        [*head, resolved.model_copy(update={"subtask_id": "s1"})],
        [*head, resolved.model_copy(update=limits)],
        [*head, resolved, resolved.model_copy(update={"seq": resolved.seq + 1})],
        # The incident says something else, or more.
        [
            *head[:at],
            head[at].model_copy(update={"detail": head[at].detail + "\n"}),
            *head[at + 1 :],
            resolved,
        ],
        # The session was spawned with no sandbox on the record.
        [
            *head[:layer],
            head[layer].model_copy(update={"state": ABSENT}),
            *head[layer + 1 :],
            resolved,
        ],
        # The run goes on with no word of a person.
        [*head[: at + 1], resolved],
    ]
    for forged in refused:
        with pytest.raises(CorruptEventLogError):
            replay(forged)


def test_a_release_moves_no_policy_limits_and_a_change_of_limits_is_never_written_as_one(
    tmp_path: Path,
) -> None:
    rig = _halted(tmp_path)
    resolved, _ = _resolve(rig.run_dir)
    row = json.loads(resolved.model_dump_json())
    IncidentResolved.model_validate_json(json.dumps(row))
    for given in (
        {"new_sha256": "a" * 64},
        {"subtask_id": "s1"},
        {"by": "rule", "rule": True},
        {"omitted": 1},
        {"cause": "managed_settings_changed"},
        {"cause": "run_records_changed"},
    ):
        with pytest.raises(ValueError):  # noqa: PT011 - any refusal of the line
            IncidentResolved.model_validate_json(json.dumps(row | given))


@pytest.mark.parametrize("before", ["incident", "end", "leftover_read", "halted"])
def test_a_resume_killed_anywhere_ends_at_the_one_halt_a_person_may_release(
    tmp_path: Path, before: str
) -> None:
    rig = _stopped(tmp_path)
    loop = rig.open()
    if before == "end":
        # The incident is written, and the process dies before the session is ended.
        def dead() -> None:
            raise KilledError

        rig.dispatcher.end_leftovers = dead  # type: ignore[method-assign]
    else:
        dies_at(loop, 1, before)
    assert outcome(loop.resume) == "killed"
    loop.close()
    if before == "end":
        del rig.dispatcher.end_leftovers
    _resumed(rig)
    assert [line["cause"] for line in _lines(rig.run_dir, "incident")] == ["start_unrecorded"]
    assert len(_lines(rig.run_dir, "halted")) == 1
    _resolve(rig.run_dir)
    assert _resumed(rig) == "done"


# --- a refusal before the left-over sessions are looked at ---------------------------------------


@pytest.mark.parametrize("how", ["run", "resume"])
def test_the_credential_files_are_gone_where_the_sandbox_is_missing_now(
    tmp_path: Path, how: str
) -> None:
    rig = _stopped(tmp_path)
    loop = rig.open()
    # As a run that does not allow the sandbox's absence: this process finds none.
    loop.config = loop.config.model_copy(update={"os_layer_absent": "refuse"})
    loop.record.emit(OsLayerChecked(**loop.record.envelope(), state=ABSENT, as_recorded=None))
    before = (rig.run_dir / "events.jsonl").read_bytes()
    assert "RunStateError" in outcome(getattr(loop, how))
    loop.close()
    assert _left(rig) == []
    # Nothing else was done: the session is as it was, for the resume that may go on.
    assert (rig.run_dir / "events.jsonl").read_bytes() == before
    assert not (rig.run_dir / "sessions" / SID / "after_stop.json").exists()


def test_the_credential_files_are_gone_where_a_replaced_credential_is_refused(
    tmp_path: Path,
) -> None:
    rig = _stopped(tmp_path)
    loop = rig.open()
    word = CredentialReplaced(was="a" * 12, now="b" * 12, by="a person")
    said = outcome(lambda: loop.resume(credential_replaced=word))
    loop.close()
    assert "a credential is replaced only for" in said
    assert _left(rig) == []


def test_the_real_dispatcher_is_one_the_loop_asks_to_remove_them(tmp_path: Path) -> None:
    # The loop asks only a dispatcher that offers it: one that lost the method would be passed by.
    assert isinstance(_real(tmp_path), RemovesLeftCredentials)
