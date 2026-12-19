"""A role session the hooks refuse everything is stopped by its orchestrator, not its turn limit.

Measured in a shakedown run: once its sentinel halted, a role session spent over 900 calls and
more than three hours to its turn limit with every call refused. The orchestrator now watches the
session while it waits for it: a halting line of the sentinel on the hook log, or a run of hook
refusals in the stream as long as the run's ``limits.stall_refusals``, stops the session at once,
as infrastructure under a cause of its own.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from physgate.hooks.sentinel import HALTING
from physgate.orchestrator.budget import SessionEnd
from physgate.orchestrator.run_config import MAX_STALL_REFUSALS, RunLimits
from physgate.orchestrator.session_watch import (
    LOCKOUT,
    STALLED,
    SessionWatch,
    is_hook_refusal,
    watched_end,
)
from physgate.reviewers import ending
from physgate.reviewers.ending import await_session

SESSION = "6f0c1d1e-0000-4000-8000-000000000001"
OTHER = "6f0c1d1e-0000-4000-8000-000000000002"


def _result(content: object, *, is_error: bool = True) -> dict[str, object]:
    block = {"type": "tool_result", "content": content, "is_error": is_error, "tool_use_id": "t"}
    return {"type": "user", "message": {"content": [block]}}


REFUSED = _result("PreToolUse:Bash hook error: A protected path changed; every call is refused.")
READ_REFUSED = _result([{"type": "text", "text": "PreToolUse:Read hook error: refused"}])
ANSWERED = _result("ordinary output", is_error=False)
FAILED = _result("Exit code 1\nno such file")


class Files:
    """A session's stream and hook log, written as the binary and the hooks append to them."""

    def __init__(self, tmp_path: Path) -> None:
        """Both files empty, as at the session's spawn."""
        self.stream = tmp_path / "stdout.jsonl"
        self.log = tmp_path / "state" / "hooks.log.jsonl"
        self.log.parent.mkdir()
        self.stream.write_bytes(b"")
        self.log.write_bytes(b"")

    def said(self, *events: dict[str, object]) -> None:
        with self.stream.open("a") as out:
            out.write("".join(json.dumps(e) + "\n" for e in events))

    def logged(self, **line: object) -> None:
        with self.log.open("a") as out:
            out.write(json.dumps({"hook": "sentinel", "session": SESSION, **line}) + "\n")

    def watch(self, stall_after: int = 3) -> SessionWatch:
        return SessionWatch(
            stream=self.stream,
            hook_log=self.log,
            session_id=SESSION,
            stall_after=stall_after,
            every_s=0.0,
        )


@pytest.mark.parametrize("decision", sorted(HALTING))
def test_a_halting_line_of_the_session_s_sentinel_is_a_lockout(
    tmp_path: Path, decision: str
) -> None:
    files = Files(tmp_path)
    watch = files.watch()
    assert watch() is None
    files.logged(decision=decision, paths=[])
    assert watch() == LOCKOUT
    # Named again at every later poll.
    assert watch() == LOCKOUT


@pytest.mark.parametrize(
    "line",
    [
        {"decision": "put back"},
        {"decision": "refuse"},
        {"decision": "sandbox placeholder left"},
        {"decision": "unrestorable", "session": OTHER},
        {"decision": "unrestorable", "hook": "graph"},
    ],
    ids=["a-put-back", "a-refusal", "a-placeholder", "another-session", "another-hook"],
)
def test_no_other_line_is_a_lockout(tmp_path: Path, line: dict[str, object]) -> None:
    files = Files(tmp_path)
    watch = files.watch()
    files.logged(**line)
    assert watch() is None


def test_as_many_hook_refusals_in_a_row_as_the_limit_stall_the_session(tmp_path: Path) -> None:
    files = Files(tmp_path)
    watch = files.watch(stall_after=3)
    files.said(REFUSED, READ_REFUSED)
    assert watch() is None
    files.said(REFUSED)
    assert watch() == STALLED


def test_any_other_result_starts_the_count_again(tmp_path: Path) -> None:
    files = Files(tmp_path)
    watch = files.watch(stall_after=3)
    files.said(REFUSED, REFUSED, ANSWERED, REFUSED, REFUSED, FAILED, REFUSED, REFUSED)
    assert watch() is None
    assert watch.refused_in_a_row == 2


def test_a_refusal_s_words_in_a_command_s_output_are_no_refusal() -> None:
    told = "PreToolUse:Bash hook error: printed by the command"
    assert is_hook_refusal(REFUSED["message"]["content"][0])  # type: ignore[index]
    assert not is_hook_refusal(_result(told, is_error=False)["message"]["content"][0])  # type: ignore[index]
    assert not is_hook_refusal(_result("Exit code 1\n" + told)["message"]["content"][0])  # type: ignore[index]
    assert not is_hook_refusal({"type": "text", "text": told})


def test_a_line_written_in_two_parts_is_read_once_whole(tmp_path: Path) -> None:
    files = Files(tmp_path)
    watch = files.watch(stall_after=2)
    text = json.dumps(REFUSED) + "\n"
    with files.stream.open("a") as out:
        out.write(text + text[:20])
    assert watch() is None
    with files.stream.open("a") as out:
        out.write(text[20:])
    assert watch() == STALLED


def test_files_it_cannot_read_stop_nothing(tmp_path: Path) -> None:
    watch = SessionWatch(
        stream=tmp_path / "missing.jsonl",
        hook_log=tmp_path / "missing.log",
        session_id=SESSION,
        stall_after=1,
        every_s=0.0,
    )
    assert watch() is None
    link = tmp_path / "linked.jsonl"
    target = tmp_path / "target.jsonl"
    target.write_text(json.dumps(REFUSED) + "\n")
    link.symlink_to(target)
    assert (
        SessionWatch(stream=link, hook_log=link, session_id=SESSION, stall_after=1, every_s=0.0)()
        is None
    )


def test_the_files_are_read_at_most_once_per_interval(tmp_path: Path) -> None:
    files = Files(tmp_path)
    now = [0.0]
    watch = SessionWatch(
        stream=files.stream,
        hook_log=files.log,
        session_id=SESSION,
        stall_after=1,
        every_s=5.0,
        clock=lambda: now[0],
    )
    assert watch() is None
    files.said(REFUSED)
    now[0] = 4.0
    assert watch() is None
    now[0] = 5.0
    assert watch() == STALLED


def test_each_cause_is_an_end_of_the_machine_s_own() -> None:
    assert watched_end(LOCKOUT) == SessionEnd(outcome="infrastructure", cause="sentinel_lockout")
    assert watched_end(STALLED) == SessionEnd(outcome="infrastructure", cause="stalled_on_refusals")
    with pytest.raises(ValueError, match="no watch"):
        watched_end("turn_limit")


def test_the_stall_limit_is_a_bounded_run_parameter_with_a_default() -> None:
    assert RunLimits().stall_refusals == 20
    assert RunLimits(stall_refusals=1).stall_refusals == 1
    for wrong in (0, MAX_STALL_REFUSALS + 1):
        with pytest.raises(ValueError, match="stall_refusals"):
            RunLimits(stall_refusals=wrong)


def test_the_wait_stops_the_session_the_moment_its_watch_names_a_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ending, "GRACE_S", 0.5)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    asked = [0]

    def watch() -> str | None:
        asked[0] += 1
        return LOCKOUT if asked[0] >= 2 else None

    began = time.monotonic()
    ended = await_session(process, None, 60.0, poll_s=0.05, stop_when=watch)
    assert time.monotonic() - began < 30.0
    assert process.poll() is not None
    assert ended.stopped_for == LOCKOUT
    assert not ended.timed_out


def test_without_a_watch_the_wait_is_what_it_was() -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    ended = await_session(process, None, 60.0, poll_s=0.05)
    assert ended.stopped_for is None
    assert (ended.exit_code, ended.timed_out) == (0, False)
