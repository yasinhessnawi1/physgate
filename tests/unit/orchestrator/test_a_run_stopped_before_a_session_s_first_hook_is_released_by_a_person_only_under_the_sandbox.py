"""A run stopped in a session's first seconds: its credential goes, and a person may release it.

The harness records a session's process before the session runs, and the session's first hook
writes the record a resume compares with. A run stopped between the two leaves no such record, and
every resume used to refuse, for good, with the session's credential files still on disk. Now:

- the credential files are removed before any refusal of the leftovers' stop, whatever refuses;
- under the OS layer, with the stop confirmed, the stream empty and the hook log holding nothing,
  the resume records an incident of its own (``start_unrecorded``) and halts. A person at a
  terminal resolves it, and the attempt starts again with a new session;
- where any one of these is missing the resume refuses as it did. A session that removed its own
  record leaves the same gap, so without the sandbox nothing tells the two apart.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, KilledError, Rig, plan
from test_a_session_end_s_findings_are_recorded_before_its_incidents_and_a_kill_writes_the_rest import (  # noqa: E501
    dies_at,
    kinds,
    lines,
    outcome,
)
from test_a_session_s_findings_are_on_the_record_before_it_is_ended import STARTED, _real

from physgate.orchestrator import dispatch
from physgate.orchestrator.events import OsLayerChecked
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.ports import Leftover, SessionReport, SessionRequest, SpawnHook
from physgate.oslayer.probe import Absent, Present

PRESENT = Present(mechanism="bubblewrap", claude_version="2.1.301")
ABSENT = Absent(reason="no sandbox here")
#: No real secret: what a session's credential files hold here.
MADE_UP = "made-up-for-this-test"
#: Every file a credential is put in, by either mode, in the session's own directory.
CREDENTIAL_FILES = ("state/key", "state/key-helper.sh", "config/.credentials.json")
SID = "sess-1"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _spawned_dir(run_dir: Path, sid: str = SID) -> Path:
    """A session's directory as its orchestrator leaves it before the session's first hook."""
    sdir = run_dir / "sessions" / sid
    record = {"pid": 999_999, "started": STARTED, "session_id": sid}
    _write(sdir / "process.json", json.dumps(record))
    _write(sdir / "stdout.jsonl", "")
    # What stood in the worktree before, as the sweep at a resume reads it: nothing.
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


def _left(rig: Rig) -> list[str]:
    sdir = rig.run_dir / "sessions" / SID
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
    assert SID in refused.value.context["credentials_left"]
    # The other files of the session are gone, and nothing was removed through the link.
    assert not (sdir / "state" / "key").exists()
    assert (moved / ".credentials.json").exists()
