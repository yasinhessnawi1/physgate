"""A role session leaves nothing running, and nothing written, by the orchestrator's first git call.

The sentinel's last check runs at the session's SessionEnd hook. Before, the dispatcher went on
from the session's exit to its commit with whatever the session had started still running: a
process left behind could write a put-back root after that last check and before, or after, the
orchestrator's git calls, and nothing would put it back.

Here a stand-in binary plays the session exactly as the runtime's hooks see one: it runs the
generated SessionStart command (the sentinel takes its record), starts inert children, runs the
generated SessionEnd command, and exits with a completed result. Each child tries to write an inert
marker into a temporary put-back root after SessionEnd:

- a sleep loop that writes a second after the session has gone;
- the same, ignoring SIGTERM;
- a double fork whose grandchild calls ``setsid`` and outlives the parent between it and the
  session;
- a child that writes between SessionEnd and the session's exit, and then sleeps.

The orchestrator's commit is wrapped so that each test sees the world at its first git call: no
child running, the root holding nothing new. The children must also have been found and stopped
(named in the session's end record), so a run where the collection missed one fails rather than
passing because the child had not yet written.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from left_session import spawn_logged
from orch_helpers import make_config

from physgate.hooks.registry import REGISTRY
from physgate.hooks.sentinel import HALTING, JOURNAL_CHANGED
from physgate.hooks.settings import InstallRequest, install
from physgate.hooks.state import LOG_NAME
from physgate.orchestrator import dispatch, processes
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import ClaudeDispatcher, Installed
from physgate.orchestrator.exceptions import InvocationError, OrchestratorError
from physgate.orchestrator.git import head_of
from physgate.orchestrator.install import InstallFacts
from physgate.orchestrator.left_out import WORKTREE_NOT_HELD
from physgate.orchestrator.merge import RunGit, commit_attempt
from physgate.orchestrator.ports import SessionRequest
from physgate.orchestrator.processes import started_at
from physgate.orchestrator.run_config import RunBounds
from physgate.reviewers import ending
from physgate.state.store import Store

MODEL = "claude-sonnet-5"
#: A held-out task's canary, shown in the stream by the ``canary`` stand-in.
CANARY = "0123456789abcdef0123456789abcdef"
MARKER = "inert-marker.txt"
GITENV = {
    "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
    "HOME": "/nonexistent",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}

#: The stand-in session. ``FLAGS``, ``ROOT``, ``JOURNAL``, ``MODE``, ``PAUSE`` and the like are
#: prepended.
#: Every child writes its pid to ``FLAGS/pids`` and only ever writes ``ROOT/MARKER``, an inert line
#: of text, or, in the mode that says so, the journal's first byte.
SESSION = r"""
import json, os, shlex, signal, subprocess, sys, time

argv = sys.argv[1:]
if argv == ["--version"]:
    print("2.1.272 (Claude Code)")
    sys.exit(0)
settings = json.load(open(argv[argv.index("--settings") + 1]))
session_id = argv[argv.index("--session-id") + 1]
me = os.getpid()


def hook(event):
    command = settings["hooks"][event][0]["hooks"][0]["command"]
    body = json.dumps({"session_id": session_id, "cwd": os.getcwd(), "hook_event_name": event})
    subprocess.run(shlex.split(command), input=body.encode(), capture_output=True, check=False)


def note(pid):
    with open(os.path.join(FLAGS, "pids"), "a") as out:
        out.write(f"{pid}\n")


def write_marker():
    with open(os.path.join(ROOT, MARKER), "w") as out:
        out.write("inert\n")


def after_the_session_then_write():
    # Wait for the session to have gone, then a second more, then write.
    while True:
        try:
            os.kill(me, 0)
        except ProcessLookupError:
            break
        if os.getppid() != me and MODE not in ("setsid", "orphan"):
            break
        time.sleep(0.05)
    time.sleep(1.0)
    write_marker()
    time.sleep(120)


hook("SessionStart")
os.makedirs("modules/power", exist_ok=True)
open("modules/power/a.py", "w").write("x = 2\n")
if MODE in ("sleeper", "deaf"):
    pid = os.fork()
    if pid == 0:
        if MODE == "deaf":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
        after_the_session_then_write()
        os._exit(0)
    note(pid)
elif MODE == "setsid":
    pid = os.fork()
    if pid == 0:
        os.setsid()
        grandchild = os.fork()
        if grandchild == 0:
            after_the_session_then_write()
            os._exit(0)
        note(grandchild)
        # Long enough for the orchestrator's collection to see the grandchild under it.
        time.sleep(0.8)
        os._exit(0)
    os.waitpid(pid, 0)
elif MODE == "held":
    # A child running when the session ends, which writes nothing: the stop's own failure is what
    # refuses the attempt, never a write racing the check after it. The session ends once the
    # child says it runs, not after a time.
    pid = os.fork()
    if pid == 0:
        open(os.path.join(FLAGS, "ready"), "w").close()
        time.sleep(120)
        os._exit(0)
    note(pid)
    while not os.path.exists(os.path.join(FLAGS, "ready")):
        time.sleep(0.02)
elif MODE == "between":
    pid = os.fork()
    if pid == 0:
        while not os.path.exists(os.path.join(FLAGS, "session-end-ran")):
            time.sleep(0.02)
        write_marker()
        open(os.path.join(FLAGS, "written"), "w").close()
        time.sleep(120)
        os._exit(0)
    note(pid)
elif MODE == "orphan":
    # A grandchild left in the session's group whose parent exits at once: in the group, not
    # in the tree.
    pid = os.fork()
    if pid == 0:
        grandchild = os.fork()
        if grandchild == 0:
            after_the_session_then_write()
            os._exit(0)
        note(grandchild)
        os._exit(0)
    os.waitpid(pid, 0)
elif MODE in ("halted", "forget", "erase", "corrupt", "link"):
    sdir = os.path.dirname(os.path.dirname(argv[argv.index("--settings") + 1]))
    record = os.path.join(sdir, "state", "sessions", session_id, "sentinel", "baseline.json")
    pid = os.fork()
    if pid == 0:
        while not os.path.exists(os.path.join(FLAGS, "session-end-ran")):
            time.sleep(0.02)
        if MODE == "halted":
            # The sentinel's own record says it halted: its check then compares nothing.
            base = json.load(open(record))
            base["halted"] = "inert"
            json.dump(base, open(record, "w"))
            write_marker()
        elif MODE == "erase":
            # The sentinel's own record is gone, and a protected file with it.
            os.unlink(record)
            os.unlink(os.path.join(ROOT, "kept.txt"))
        elif MODE == "corrupt":
            # The sentinel's own record no longer parses: its check cannot complete.
            with open(record, "w") as out:
                out.write("not a record")
        elif MODE == "forget":
            # The sentinel's own record is gone: its check takes a new one, the change included.
            # The change keeps the file's size and mode: only its bytes differ.
            os.unlink(record)
            with open(os.path.join(ROOT, "kept.txt"), "w") as out:
                out.write("KEPT\n")
        else:
            os.symlink(os.path.join(FLAGS, "victim.txt"), os.path.join(sdir, "ended.json"))
        open(os.path.join(FLAGS, "written"), "w").close()
        time.sleep(120)
        os._exit(0)
    note(pid)
elif MODE == "locked":
    # The sentinel halted: its line on the hook log, as it writes one. The session goes on calling.
    sdir = os.path.dirname(os.path.dirname(argv[argv.index("--settings") + 1]))
    line = {"hook": "sentinel", "session": session_id, "decision": "unrestorable", "paths": []}
    with open(os.path.join(sdir, "state", "hooks.log.jsonl"), "a") as out:
        out.write(json.dumps(line) + "\n")
elif MODE == "stalled":
    # Every call refused by a hook, as the binary reports each, and the session goes on calling.
    told = "PreToolUse:Bash hook error: refused"
    block = {"type": "tool_result", "content": told, "is_error": True, "tool_use_id": "t"}
    refused = {"type": "user", "message": {"content": [block]}}
    sys.stdout.write((json.dumps(refused) + "\n") * 25)
    sys.stdout.flush()
elif MODE == "journal rewritten":
    # The graph journal's first byte, in its place: its size and its file are what they were.
    with open(JOURNAL, "r+b") as out:
        out.write(b"x")
elif MODE == "journal grown":
    with open(JOURNAL, "ab") as out:
        out.write(b'{"inert": 2}\n')
elif MODE == "journal after":
    # The same rewrite, by a child, once the session's own last check has run.
    pid = os.fork()
    if pid == 0:
        while not os.path.exists(os.path.join(FLAGS, "session-end-ran")):
            time.sleep(0.02)
        with open(JOURNAL, "r+b") as out:
            out.write(b"x")
        open(os.path.join(FLAGS, "written"), "w").close()
        time.sleep(120)
        os._exit(0)
    note(pid)
elif MODE in ("node then journal", "node then growth"):
    # A graph node file that no longer holds what the journal says: the last check halts on it.
    nodes = os.path.join(os.path.dirname(JOURNAL), "nodes")
    with open(os.path.join(nodes, sorted(os.listdir(nodes))[0]), "a") as out:
        out.write(" ")
elif MODE == "tamper":
    pid = os.fork()
    if pid == 0:
        while not os.path.exists(os.path.join(FLAGS, "session-end-ran")):
            time.sleep(0.02)
        config = argv[argv.index("--settings") + 1].replace("settings.json", "session-config.json")
        with open(config, "a") as out:
            out.write(" ")
        open(os.path.join(FLAGS, "written"), "w").close()
        time.sleep(120)
        os._exit(0)
    note(pid)
time.sleep(PAUSE)
hook("SessionEnd")
if MODE == "node then journal":
    # The journal's first byte, once the session's own last check has halted for the node file.
    with open(JOURNAL, "r+b") as out:
        out.write(b"x")
elif MODE == "node then growth":
    with open(JOURNAL, "ab") as out:
        out.write(b'{"inert": 2}\n')
elif MODE == "refused for the journal":
    # The sentinel saved its halt and was stopped before the finding's line: it refuses on.
    sdir = os.path.dirname(os.path.dirname(argv[argv.index("--settings") + 1]))
    record = os.path.join(sdir, "state", "sessions", session_id, "sentinel", "baseline.json")
    base = json.load(open(record))
    base["halted"] = JOURNAL_WORDS
    json.dump(base, open(record, "w"))
if MODE.startswith("last "):
    # What the sentinel's own last check wrote as the session ended, too late for any watch.
    sdir = os.path.dirname(os.path.dirname(argv[argv.index("--settings") + 1]))
    line = {"hook": "sentinel", "session": session_id, "decision": MODE[5:], "paths": []}
    with open(os.path.join(sdir, "state", "hooks.log.jsonl"), "a") as out:
        out.write(json.dumps(line) + "\n")
if MODE.startswith("log-"):
    # A line no hook writes, in the hook layer's log: cut short, not an object, or a field of the
    # wrong type. What the log says of the session's reaping can then not be read.
    sdir = os.path.dirname(os.path.dirname(argv[argv.index("--settings") + 1]))
    bad = {
        "log-truncated": '{"session": "%s", "decision": "reaper_unver' % session_id,
        "log-not-object": '["reaper_unverified"]',
        "log-wrong-type": json.dumps({"session": session_id, "decision": ["reaper_unverified"]}),
    }[MODE]
    with open(os.path.join(sdir, "state", "hooks.log.jsonl"), "a") as out:
        out.write(bad + "\n")
open(os.path.join(FLAGS, "session-end-ran"), "w").close()
if MODE in ("between", "tamper", "halted", "forget", "erase", "corrupt", "link", "journal after"):
    while not os.path.exists(os.path.join(FLAGS, "written")):
        time.sleep(0.02)
usage = {"input_tokens": 3, "output_tokens": 5}
# The ``canary`` session read a held-out file by a path no hook judged: its stream shows it.
shown = "1\t" + CANARY if MODE == "canary" else "ordinary output"
lines = [
    {"type": "user", "message": {"content": [{"type": "tool_result", "content": shown}]}},
    {"type": "assistant", "message": {"id": "m1", "model": MODEL_NAME, "usage": usage}},
    {
        "type": "result",
        "is_error": False,
        "terminal_reason": "completed",
        "modelUsage": {MODEL_NAME: {"inputTokens": 3, "outputTokens": 5}},
    },
]
sys.stdout.write("".join(json.dumps(line) + "\n" for line in lines))
sys.stdout.flush()
sys.exit(0)
"""

FACTS = InstallFacts(
    path="/i",
    interpreter="/i/bin/python",
    owner_is_session_user=True,
    files_with_write_bits=0,
    files_with_second_links=0,
    stdlib="/lib",
    stdlib_writable=True,
    state_filesystem="apfs",
    state_on_local_disk=True,
)


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, env=GITENV, capture_output=True, check=True)


def _layout(root: Path) -> tuple[RunGit, Path]:
    repo = root / "target"
    (repo / "modules" / "power").mkdir(parents=True)
    (repo / "modules" / "power" / "base.py").write_text("x = 1\n")
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "initial")
    run = RunGit(repo=repo, run_dir=root / "run", run_id="run-1")
    run.open_run_branch(head_of(repo, "master"))
    store_root = run.run_dir / "store"
    Store(store_root).close()
    return run, store_root


@pytest.fixture
def leftovers() -> Iterator[list[int]]:
    """Pids a test's session started; any still running when it ends is killed."""
    pids: list[int] = []
    yield pids
    for pid in pids:
        if started_at(pid) is not None:
            os.kill(pid, signal.SIGKILL)


class Session:
    """One dispatched stand-in session, and what the orchestrator saw at its first git call."""

    def __init__(self, tmp_path: Path, mode: str, *, pause: float, wall_clock_s: float) -> None:
        """Lay out the run, the stand-in binary and the temporary put-back root."""
        self.flags = tmp_path / "flags"
        self.flags.mkdir()
        self.run, self.store_root = _layout(tmp_path)
        #: The temporary put-back root: protected by the sentinel, written by no one.
        self.root = tmp_path / "guarded"
        self.root.mkdir()
        (self.root / "kept.txt").write_text("kept\n")
        binary = tmp_path / "bin" / "claude"
        binary.parent.mkdir()
        prelude = (
            f"FLAGS = {str(self.flags)!r}\nROOT = {str(self.root)!r}\nMODE = {mode!r}\n"
            f"JOURNAL = {str(self.store_root / 'journal.jsonl')!r}\n"
            f"JOURNAL_WORDS = {JOURNAL_CHANGED.format(paths='journal.jsonl')!r}\n"
            f"PAUSE = {pause!r}\nMARKER = {MARKER!r}\nMODEL_NAME = {MODEL!r}\nCANARY = {CANARY!r}\n"
        )
        binary.write_text(f"#!{sys.executable}\n{prelude}{SESSION}")
        binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
        self.binary = binary
        self.wall_clock_s = wall_clock_s
        #: What the first git call found: (pids still running, root's names). None until then.
        self.at_first_git: tuple[list[int], list[str]] | None = None

    def spawned(self, session_id: str, pid: int, started: str) -> None:
        """The loop's own record of the spawn, in the run's event log."""
        spawn_logged(self.run.run_dir, [(session_id, pid, started)])

    def pids(self) -> list[int]:
        path = self.flags / "pids"
        return [int(x) for x in path.read_text().split()] if path.exists() else []

    def bounds(self) -> RunBounds:
        return RunBounds(
            binary_max_retries=0,
            session_wall_clock_s=self.wall_clock_s,
            session_max_turns=20,
            infra_retry_delays_s=(),
        )

    def dispatcher(self, monkeypatch: pytest.MonkeyPatch, **overrides: Any) -> ClaudeDispatcher:
        # A stand-in binary, older than the OS layer's pin: its sessions run without the layer,
        # which the run allows, as a development run does.
        config = make_config(bounds=self.bounds(), **{"os_layer_absent": "allow", **overrides})
        root, store_root = self.root, self.store_root

        def _install(  # noqa: ANN401
            _self: Any,
            request: SessionRequest,
            worktree: Path,
            sdir: Path,
            _temp: Path | None,
            *,
            own_temp: Path,
        ) -> Installed:
            (sdir / "state").mkdir(parents=True)
            done = install(
                InstallRequest(
                    profile="role",
                    role=request.assigned_role,
                    worktree=str(worktree),
                    own_branch=_self._run.subtask_branch(request.subtask_id),
                    store_root=str(store_root),
                    state_dir=str(sdir / "state"),
                    target_dir=str(sdir / "session"),
                    claude_config_dir=str(sdir / "config"),
                    user_home=str(sdir / "home"),
                    token_ceiling=100_000,
                    extra_protected=(str(root),),
                    sessions_root=str(sdir.parent),
                    temp_dir=str(own_temp),
                ),
                REGISTRY,
            )
            return Installed(
                settings=str(done.settings_path),
                config=str(done.config_path),
                spawn_args=done.spawn_args,
                spawn_env=dict(done.spawn_env),
            )

        original = commit_attempt

        def first_git_call(*args: Any, **kwargs: Any) -> str:  # noqa: ANN401
            running = [pid for pid in self.pids() if started_at(pid) is not None]
            self.at_first_git = (running, sorted(p.name for p in self.root.iterdir()))
            return original(*args, **kwargs)

        monkeypatch.setattr(ClaudeDispatcher, "_install", _install)
        monkeypatch.setattr(ClaudeDispatcher, "environment", lambda _self: FACTS)
        monkeypatch.setattr(dispatch, "binary_version", lambda _binary: config.claude_version)
        monkeypatch.setattr(dispatch, "commit_attempt", first_git_call)
        return ClaudeDispatcher(
            config=config,
            run=self.run,
            store_root=self.store_root,
            # The installation is this interpreter's environment, as the hooks are installed.
            install_bin=Path(sys.executable).parent / "physgate",
            binary=str(self.binary),
            base_url=None,
            credential=Credential(mode="api_key", secret="not-a-key"),
            review_root=Path("/nonexistent/review-scratch"),
        )

    def request(self) -> SessionRequest:
        return SessionRequest(
            subtask_id="s1",
            attempt=1,
            assigned_role="electrical",
            spec_path=".physgate/specs/s1.md",
            module_dir="modules/power",
            model=MODEL,
            repair_instruction=None,
            bounds=self.bounds(),
        )


def _settle(check: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


@pytest.mark.parametrize("mode", ["sleeper", "deaf", "setsid"])
def test_a_child_that_would_write_after_the_session_is_stopped_before_the_first_git_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int], mode: str
) -> None:
    monkeypatch.setattr(ending, "GRACE_S", 0.5)
    session = Session(tmp_path, mode, pause=1.0, wall_clock_s=60.0)
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    children = session.pids()
    leftovers += children
    assert report.end.outcome == "completed", report
    assert children, "the stand-in started no child"
    # At the orchestrator's first git call on the attempt: nothing running, nothing written.
    assert session.at_first_git == ([], ["kept.txt"])
    ended = json.loads((Path(str(report.trajectory)).parent / "ended.json").read_text())
    # Reached: each child was found running after the session and stopped, not merely early.
    assert set(children) <= set(ended["left_running"])
    # And it never writes: past the time it would have, the root holds only what it held.
    time.sleep(2.0)
    assert sorted(p.name for p in session.root.iterdir()) == ["kept.txt"]
    assert all(started_at(pid) is None for pid in children)


@pytest.mark.parametrize(("mode", "found"), [("canary", CANARY), ("plain", None)])
def test_a_held_out_canary_a_session_displayed_reaches_its_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, found: str | None
) -> None:
    """The dispatcher's own scan of the stream, end to end: what the loop's incident reads."""
    session = Session(tmp_path, mode, pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch, held_out_canaries=(CANARY,))
    report = dispatcher.run(session.request(), session.spawned)
    assert report.end.outcome == "completed", report
    assert report.held_out_seen == found


@pytest.mark.parametrize("pinned", [True, False], ids=["pinned", "the-binary-s-own"])
def test_a_session_s_record_names_the_shell_its_commands_run_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pinned: bool
) -> None:
    """Where the installer pins the shell (the reaper's, on macOS), the spawn record says which."""
    from physgate.oslayer.reaper import SHELL

    session = Session(tmp_path, "plain", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    installed = ClaudeDispatcher._install

    def install(*args: Any, **kwargs: Any) -> Installed:  # noqa: ANN401
        done: Installed = installed(*args, **kwargs)
        env = {**done.spawn_env, "CLAUDE_CODE_SHELL": SHELL} if pinned else done.spawn_env
        return done.model_copy(update={"spawn_env": env})

    monkeypatch.setattr(ClaudeDispatcher, "_install", install)
    report = dispatcher.run(session.request(), session.spawned)
    assert report.end.outcome == "completed", report
    record = json.loads(_process_record(session).read_text())
    assert record["command_shell"] == (SHELL if pinned else None)


@pytest.mark.parametrize("gone_at", ["before_the_read", "after_the_read"])
def test_a_session_whose_stream_is_gone_halts_and_is_never_scanned_as_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gone_at: str
) -> None:
    """The stream was opened before the session ran: one that is not there was removed."""
    session = Session(tmp_path, "plain", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch, held_out_canaries=(CANARY,))
    original = dispatch.read_captured

    def read_then_lose(
        stream: Path, data: bytes | None = None, *, own_tail_of: str | None = None
    ) -> Any:  # noqa: ANN401
        if gone_at == "before_the_read":
            stream.unlink()
        captured = original(stream, data, own_tail_of=own_tail_of)
        stream.unlink(missing_ok=True)
        return captured

    monkeypatch.setattr(dispatch, "read_captured", read_then_lose)
    with pytest.raises(InvocationError, match="gone"):
        dispatcher.run(session.request(), session.spawned)
    assert session.at_first_git is None


def test_a_write_between_session_end_and_the_stop_is_put_back_before_the_first_git_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    session = Session(tmp_path, "between", pause=0.0, wall_clock_s=60.0)
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    children = session.pids()
    leftovers += children
    assert report.end.outcome == "completed", report
    assert session.at_first_git == ([], ["kept.txt"])
    sdir = Path(str(report.trajectory)).parent
    ended = json.loads((sdir / "ended.json").read_text())
    assert set(children) <= set(ended["left_running"])
    marker = str(session.root / MARKER)
    # The sentinel's check, run again after the stop, put it back: moved aside, not deleted.
    assert ended["sentinel_after_stop"]["put_back"] == [marker]
    log = [
        json.loads(line)
        for line in (sdir / "state" / "hooks.log.jsonl").read_text().split("\n")
        if line
    ]
    put_back = [r for r in log if r.get("decision") == "put back"]
    assert [r["paths"] for r in put_back] == [[marker]]
    assert put_back[0]["event"] == "SessionEnd"


def test_a_check_that_cannot_run_after_the_stop_refuses_before_any_git_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """A child that changes the sentinel's configuration after SessionEnd: no check, no commit."""
    session = Session(tmp_path, "tamper", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    with pytest.raises(InvocationError, match="sentinel"):
        dispatcher.run(session.request(), session.spawned)
    leftovers += session.pids()
    assert session.at_first_git is None
    assert session.pids() and all(started_at(pid) is None for pid in session.pids())


@pytest.mark.parametrize(
    ("mode", "cause"), [("locked", "sentinel_lockout"), ("stalled", "stalled_on_refusals")]
)
def test_a_session_every_call_of_which_is_refused_is_stopped_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, cause: str
) -> None:
    """A sentinel refusing every call, or a run of refusals, ends the session before its clock.

    As infrastructure, under a cause that says which.
    """
    monkeypatch.setattr(ending, "GRACE_S", 0.5)
    session = Session(tmp_path, mode, pause=120.0, wall_clock_s=90.0)
    began = time.monotonic()
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    assert time.monotonic() - began < 45.0
    assert (report.end.outcome, report.end.cause) == ("infrastructure", cause)
    ended = json.loads(
        (session.run.run_dir / "sessions" / report.session_id / "ended.json").read_text()
    )
    assert not ended["timed_out"]
    assert session.at_first_git is None


#: The halt the loop judges by itself once a session completed.
LOOP_JUDGES = {"node mismatch"}


@pytest.mark.parametrize("decision", sorted(HALTING - LOOP_JUDGES))
def test_a_session_whose_last_check_halted_is_never_committed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decision: str
) -> None:
    """The check after the stop only refuses again then: the halt is read where it was written.

    The session ends as one the watch stops for the same line does.
    """
    session = Session(tmp_path, f"last {decision}", pause=0.0, wall_clock_s=60.0)
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    assert (report.end.outcome, report.end.cause) == ("infrastructure", "sentinel_lockout")
    assert report.attempt_commit is None and session.at_first_git is None


@pytest.mark.parametrize("decision", ["put back", *sorted(LOOP_JUDGES)])
def test_a_last_check_whose_finding_the_loop_judges_or_that_halted_nothing_is_no_lockout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decision: str
) -> None:
    session = Session(tmp_path, f"last {decision}", pause=0.0, wall_clock_s=60.0)
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    assert report.end.outcome == "completed" and report.attempt_commit is not None
    assert report.node_files_halted == (decision == "node mismatch")


def test_a_withheld_file_still_wrong_at_the_commit_is_the_incident_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = Session(tmp_path, "last withheld", pause=0.0, wall_clock_s=60.0)
    monkeypatch.setattr(dispatch, "withheld_before_commit", lambda _config: "a second name")
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    assert report.withheld_problems == "a second name"
    assert report.end.outcome == "completed" and report.attempt_commit is not None


def test_a_session_stopped_at_its_clock_leaves_no_setsid_grandchild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """At the wall clock the tree walk alone misses a grandchild that left it; the stop does not."""
    session = Session(tmp_path, "setsid", pause=60.0, wall_clock_s=3.0)
    report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    children = session.pids()
    leftovers += children
    assert report.end.outcome == "infrastructure" and report.end.cause == "wall_clock"
    assert children
    assert _settle(lambda: all(started_at(pid) is None for pid in children), 1.0)
    time.sleep(2.0)
    assert sorted(p.name for p in session.root.iterdir()) == ["kept.txt"]
    ended = json.loads(
        (session.run.run_dir / "sessions" / report.session_id / "ended.json").read_text()
    )
    assert ended["timed_out"] and set(children) <= set(ended["left_running"])


def _refused_before_git(session: Session, dispatcher: ClaudeDispatcher) -> dict[str, Any]:
    """Run the attempt, which must be refused before any git call; return what it recorded."""
    with pytest.raises(InvocationError, match="no git call follows"):
        dispatcher.run(session.request(), session.spawned)
    assert session.at_first_git is None
    (record,) = session.run.run_dir.glob("sessions/*/after_stop.json")
    assert not (record.parent / "ended.json").exists()
    settled: dict[str, Any] = json.loads(record.read_text())
    # The sentinel's check ran all the same, after the stop.
    assert settled["sentinel_after_stop"]["refused"] is None
    assert settled["sentinel_after_stop"]["exit"] == 0
    return settled


def test_a_stop_that_leaves_a_survivor_refuses_the_attempt_before_any_git_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The stop exhausted (here it stops nothing): the table, read again, still shows the child."""
    session = Session(tmp_path, "held", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    monkeypatch.setattr(ending, "stop_all", lambda procs: ())
    try:
        settled = _refused_before_git(session, dispatcher)
    finally:
        leftovers += session.pids()
    assert settled["stop_unconfirmed"].startswith("still running after the stop")
    assert str(session.pids()[0]) in settled["stop_unconfirmed"]


def test_a_process_table_that_cannot_be_read_refuses_the_attempt_before_any_git_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    session = Session(tmp_path, "held", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    monkeypatch.setattr(dispatch, "process_rows", lambda: None, raising=False)
    try:
        settled = _refused_before_git(session, dispatcher)
    finally:
        leftovers += session.pids()
    assert settled["stop_unconfirmed"] == "the process table could not be read"


def test_a_stop_denied_its_signal_refuses_the_attempt_before_any_git_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    session = Session(tmp_path, "held", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)

    def denied(pid: int, sig: int) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(ending, "_send", denied)
    try:
        settled = _refused_before_git(session, dispatcher)
    finally:
        leftovers += session.pids()
    assert "PermissionError" in settled["stop_unconfirmed"]


def _files(top: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(top)): p.read_bytes()
        for p in sorted(top.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def test_a_directory_moved_to_the_worktree_s_path_after_its_checks_refuses_the_attempt_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every check of the session passes: the stop is confirmed, the sentinel's check after it
    # puts nothing back, and every protected path reads as it was recorded. Then another
    # directory lies at the worktree's path, a copy of it with the protected paths as they were
    # (two renames, which a session without the OS layer can make). The harness's own writes after
    # the session (the sweep, the series collection, the clearing, the commit) act on the
    # directory the installer recorded: the attempt is refused before the first of them, and the
    # other directory, an outbox record and a scratch note in it, is left exactly as it was.
    session = Session(tmp_path, "plain", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    other = tmp_path / "another-directory"
    checked = dispatch.check_after_stop
    swapped: list[tuple[Path, dict[str, bytes]]] = []

    def check_then_swap(
        check: Any,  # noqa: ANN401
        session_id: str,
        cwd: Path,
        env: dict[str, str],
        state: Path,
    ) -> dict[str, Any]:
        done: dict[str, Any] = checked(check, session_id, cwd, env, state)
        shutil.copytree(cwd, other, symlinks=True)
        (other / ".physgate" / "series").mkdir(parents=True, exist_ok=True)
        (other / ".physgate" / "series" / "r1.json").write_text('{"another": "trial"}\n')
        (other / ".physgate" / "scratch").mkdir(exist_ok=True)
        (other / ".physgate" / "scratch" / "note.txt").write_text("another directory's bytes\n")
        before = _files(other)
        os.rename(cwd, tmp_path / "moved-away")
        os.rename(other, cwd)
        swapped.append((cwd, before))
        return done

    monkeypatch.setattr(dispatch, "check_after_stop", check_then_swap)
    # Whatever stops the attempt, what it left in the other directory is read first.
    with pytest.raises(OrchestratorError) as stopped:
        dispatcher.run(session.request(), session.spawned)
    ((worktree, before),) = swapped
    assert _files(worktree) == before, "the harness wrote in a directory moved to the worktree"
    assert not (session.run.run_dir / "series").exists(), "a record was taken from it"
    assert session.at_first_git is None, "a git call was made on the attempt"
    assert isinstance(stopped.value, InvocationError), stopped.value
    assert str(stopped.value).startswith(f"{WORKTREE_NOT_HELD}; no git call follows")
    (record,) = session.run.run_dir.glob("sessions/*/after_stop.json")
    assert not (record.parent / "ended.json").exists()
    settled = json.loads(record.read_text())
    assert settled["worktree_not_held"] == WORKTREE_NOT_HELD
    # Nothing else refused it: the gate on the worktree's identity alone.
    assert settled["stop_unconfirmed"] is None
    assert settled["protected_changed"] == [] and settled["held_record_names"] == []
    assert settled["protected_unread"] is None and settled["tool_environment_changed"] is None
    assert settled["sentinel_after_stop"]["refused"] is None


class Died(BaseException):
    """The orchestrator killed while its session ran."""


def _orchestrator_dies(
    session: Session, dispatcher: ClaudeDispatcher, mp: pytest.MonkeyPatch
) -> None:
    def die(*_args: Any, **_kwargs: Any) -> None:  # noqa: ANN401
        raise Died

    with mp.context() as killed:
        killed.setattr(dispatch, "await_session", die)
        with pytest.raises(Died):
            dispatcher.run(session.request(), session.spawned)


def _resumed(session: Session, dispatcher: ClaudeDispatcher) -> ClaudeDispatcher:
    return ClaudeDispatcher(
        config=dispatcher._config,
        run=session.run,
        store_root=session.store_root,
        install_bin=Path(sys.executable).parent / "physgate",
        binary=str(session.binary),
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        review_root=Path("/nonexistent/review-scratch"),
    )


def test_a_resume_stops_what_a_running_role_session_left_in_its_own_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The orchestrator died; at the resume the session runs still, a grandchild in its group."""
    session = Session(tmp_path, "orphan", pause=60.0, wall_clock_s=120.0)
    dispatcher = session.dispatcher(monkeypatch)
    _orchestrator_dies(session, dispatcher, monkeypatch)
    try:
        assert _settle(lambda: bool(session.pids()), 20.0)
        (grandchild,) = session.pids()
        resumed = _resumed(session, dispatcher)
        (left,) = resumed.stop_leftovers()
        resumed.end_leftovers()
    finally:
        leftovers += session.pids()
    assert left.stopped
    ended = json.loads(
        (session.run.run_dir / "sessions" / left.session_id / "ended.json").read_text()
    )
    # Not in the session's tree when it was stopped: found in the group the harness made.
    assert grandchild in ended["left_running"]
    assert started_at(grandchild) is None
    time.sleep(2.0)
    assert sorted(p.name for p in session.root.iterdir()) == ["kept.txt"]


def _left_exited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> tuple[Session, ClaudeDispatcher, int]:
    """The orchestrator died; then its session exited, and the session's child wrote."""
    session = Session(tmp_path, "sleeper", pause=1.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    _orchestrator_dies(session, dispatcher, monkeypatch)
    try:
        assert _settle((session.root / MARKER).exists, 20.0), "the child never wrote"
    finally:
        leftovers += session.pids()
    (child,) = session.pids()
    return session, dispatcher, child


def _process_record(session: Session) -> Path:
    (record,) = session.run.run_dir.glob("sessions/*/process.json")
    return record


def test_a_resume_stops_what_an_exited_session_left_in_its_group_and_puts_its_write_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """Its record agrees with the spawn the event log holds: its group is the session's."""
    session, dispatcher, child = _left_exited(tmp_path, monkeypatch, leftovers)
    resumed = _resumed(session, dispatcher)
    (left,) = resumed.stop_leftovers()
    resumed.end_leftovers()
    assert not left.stopped  # the session itself had exited
    assert started_at(child) is None
    ended = json.loads(_process_record(session).with_name("ended.json").read_text())
    assert child in ended["left_running"]
    assert ended["sentinel_after_stop"]["put_back"] == [str(session.root / MARKER)]
    assert sorted(p.name for p in session.root.iterdir()) == ["kept.txt"]


def test_a_process_record_rewritten_to_name_a_live_process_refuses_the_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The leftover's write: the record now names this live process, which is no session."""
    session, dispatcher, child = _left_exited(tmp_path, monkeypatch, leftovers)
    record = _process_record(session)
    forged = json.loads(record.read_text()) | {
        "pid": os.getpid(),
        "started": started_at(os.getpid()),
    }
    record.write_text(json.dumps(forged))
    with pytest.raises(InvocationError, match="nothing is signalled"):
        _resumed(session, dispatcher).stop_leftovers()
    # Refused, not passed: the child is not taken for gone, nor signalled on the record's say.
    assert started_at(child) is not None
    refused = json.loads(record.with_name("after_stop.json").read_text())
    assert refused["record_refused"].startswith("the process record's pid or start time")


def test_a_forged_review_record_naming_another_run_s_session_signals_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """A review directory made for this run, named for another run's live session."""
    session = Session(tmp_path, "sleeper", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    victim_id = "33333333-3333-4333-8333-333333333333"
    marker = tmp_path / "victim"
    victim = subprocess.Popen(
        [sys.executable, "-c", VICTIM, str(marker), "--session-id", victim_id],
        start_new_session=True,
    )
    try:
        assert _settle(lambda: marker.exists() and len(marker.read_text().split()) == 2, 10.0)
        leader, member = (int(x) for x in marker.read_text().split())
        leftovers += [leader, member]
        review_root = tmp_path / "review-scratch"
        sdir = review_root / victim_id / "session"
        sdir.mkdir(parents=True)
        (sdir / "owner.json").write_text(json.dumps({"run_id": "run-1"}))
        record = {
            "pid": leader,
            "started": started_at(leader),
            "session_id": victim_id,
            "kind": "reviewer",
        }
        (sdir / "process.json").write_text(json.dumps(record))
        resumed = _resumed(session, dispatcher)
        resumed._review_root = review_root
        with pytest.raises(InvocationError, match="nothing is signalled"):
            resumed.stop_leftovers()
        time.sleep(0.5)
        assert started_at(leader) is not None and started_at(member) is not None
        refused = json.loads((sdir / "after_stop.json").read_text())
        assert refused["record_refused"] == "the event log records no spawn of this session"
    finally:
        victim.kill()
        victim.wait()


def test_a_sentinel_record_deleted_after_the_session_refuses_the_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The leftover's write: the record the check compares with is gone. No pass."""
    session, dispatcher, _child = _left_exited(tmp_path, monkeypatch, leftovers)
    sdir = _process_record(session).parent
    (sdir / "state" / "sessions" / sdir.name / "sentinel" / "baseline.json").unlink()
    with pytest.raises(InvocationError, match="the resume goes no further"):
        _resumed(session, dispatcher).stop_leftovers()
    settled = json.loads((sdir / "after_stop.json").read_text())
    assert settled["sentinel_after_stop"]["refused"] == (
        "the sentinel's record of the session is missing"
    )
    assert not (sdir / "ended.json").exists()


VICTIM = r"""
import os, subprocess, sys, time
member = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
# Out of its tree, in its group: the parent of the member exits at once.
open(sys.argv[1], "w").write(f"{os.getpid()} {member.pid}")
time.sleep(120)
"""


def test_a_record_naming_another_run_s_session_signals_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """A forged record names a live session of another run, leading its own group."""
    session = Session(tmp_path, "sleeper", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    marker = tmp_path / "victim"
    victim = subprocess.Popen(
        [sys.executable, "-c", VICTIM, str(marker), "--session-id", "other-runs-session"],
        start_new_session=True,
    )
    try:
        assert _settle(
            lambda: len(marker.read_text().split()) == 2 if marker.exists() else False, 10.0
        )
        leader, member = (int(x) for x in marker.read_text().split())
        leftovers += [leader, member]
        forged = session.run.run_dir / "sessions" / "forged"
        forged.mkdir(parents=True)
        record = {"pid": leader, "started": started_at(leader), "session_id": "other-runs-session"}
        (forged / "process.json").write_text(json.dumps(record))
        with pytest.raises(InvocationError, match="nothing is signalled"):
            _resumed(session, dispatcher).stop_leftovers()
        time.sleep(0.5)
        assert started_at(leader) is not None and started_at(member) is not None
        refused = json.loads((forged / "after_stop.json").read_text())
        assert refused["record_refused"] == (
            "the process record names another session than its directory's"
        )
    finally:
        victim.kill()
        victim.wait()


BYSTANDER = r"""
import os, subprocess, sys, time
sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
open(sys.argv[1], "w").write(str(sleeper.pid))
os._exit(0)
"""


def test_a_rewritten_process_record_never_points_a_resume_s_sweep_at_another_group(
    tmp_path: Path, leftovers: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A record naming the leader of another, leaderless group: its member is never signalled."""
    session = Session(tmp_path, "sleeper", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    marker = tmp_path / "bystander"
    leader = subprocess.Popen(
        [sys.executable, "-c", BYSTANDER, str(marker)], start_new_session=True
    )
    leader.wait()
    member = int(marker.read_text()) if _settle(marker.exists, 10.0) else 0
    leftovers.append(member)
    forged = session.run.run_dir / "sessions" / "forged"
    forged.mkdir(parents=True)
    record = {"pid": leader.pid, "started": "Mon Jan  1 00:00:00 2001", "session_id": "forged"}
    (forged / "process.json").write_text(json.dumps(record))
    with pytest.raises(InvocationError, match="the resume goes no further"):
        _resumed(session, dispatcher).stop_leftovers()
    time.sleep(0.5)
    assert started_at(member) is not None


@pytest.mark.parametrize("mode", ["halted", "forget", "erase"])
def test_a_sentinel_record_rewritten_after_session_end_cannot_pass_a_changed_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int], mode: str
) -> None:
    """The check after the stop is held to the orchestrator's own record, not the sentinel's."""
    session = Session(tmp_path, mode, pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    try:
        with pytest.raises(InvocationError, match="no git call follows"):
            dispatcher.run(session.request(), session.spawned)
    finally:
        leftovers += session.pids()
    assert session.at_first_git is None
    (record,) = session.run.run_dir.glob("sessions/*/after_stop.json")
    settled = json.loads(record.read_text())
    changed = {"halted": MARKER, "forget": "kept.txt", "erase": "kept.txt"}[mode]
    assert settled["protected_changed"] == [str(session.root / changed)]


def test_a_sentinel_check_that_cannot_complete_refuses_though_no_root_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The check after the stop must complete: a record it cannot read is no pass."""
    session = Session(tmp_path, "corrupt", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    try:
        with pytest.raises(InvocationError, match="no git call follows"):
            dispatcher.run(session.request(), session.spawned)
    finally:
        leftovers += session.pids()
    assert session.at_first_git is None
    (record,) = session.run.run_dir.glob("sessions/*/after_stop.json")
    settled = json.loads(record.read_text())
    assert settled["protected_changed"] == [] and settled["stop_unconfirmed"] is None
    assert settled["sentinel_after_stop"]["refused"] == "the check recorded 'error'"


def test_an_end_record_is_never_written_through_a_link_the_session_planted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    session = Session(tmp_path, "link", pause=0.0, wall_clock_s=60.0)
    victim = session.flags / "victim.txt"
    victim.write_text("inert victim\n")
    try:
        report = session.dispatcher(monkeypatch).run(session.request(), session.spawned)
    finally:
        leftovers += session.pids()
    assert victim.read_text() == "inert victim\n"
    ended = session.run.run_dir / "sessions" / report.session_id / "ended.json"
    assert not ended.is_symlink()
    assert json.loads(ended.read_text())["exit"] == 0


class FailingPs:
    """Stands in for a module's ``subprocess``: ``ps`` fails once ``when`` holds, all else runs."""

    SubprocessError = subprocess.SubprocessError
    TimeoutExpired = subprocess.TimeoutExpired
    CompletedProcess = subprocess.CompletedProcess

    def __init__(self, how: str, when: Callable[[], bool] = lambda: True) -> None:
        self.how, self.when = how, when

    def run(self, argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:  # noqa: ANN401
        if argv[0] != "ps" or not self.when():
            return subprocess.run(argv, **kwargs)  # noqa: S603, PLW1510
        if self.how == "raises":
            raise OSError(1, "ps could not be started")
        code = 1 if self.how == "fails" else 0
        return subprocess.CompletedProcess(argv, code, stdout="", stderr="")


@pytest.mark.parametrize("how", ["raises", "fails", "empty"])
def test_a_process_table_that_cannot_be_read_never_reads_as_nothing_running(
    monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """An enumerator that failed is not an empty table: it raises, or names itself unread."""
    with monkeypatch.context() as m:
        m.setattr(processes, "subprocess", FailingPs(how))
        with pytest.raises(processes.ProcessTableError):
            processes.table()
    with monkeypatch.context() as m:
        m.setattr(dispatch, "subprocess", FailingPs(how))
        assert dispatch.process_rows() is None


def test_a_tree_that_cannot_be_enumerated_while_the_session_runs_refuses_the_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The stop's polls cannot list the tree once the session has started its child.

    The grandchild that leaves the group is then never seen, so nothing is confirmed.
    """
    session = Session(tmp_path, "setsid", pause=1.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    started = session.flags / "pids"
    monkeypatch.setattr(processes, "subprocess", FailingPs("fails", started.exists))
    try:
        settled = _refused_before_git(session, dispatcher)
    finally:
        monkeypatch.undo()
        leftovers += session.pids()
    assert "ProcessTableError" in settled["stop_unconfirmed"]


def test_a_session_whose_start_cannot_be_read_never_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The process table fails at the spawn: the held process is never let run the session."""
    session = Session(tmp_path, "sleeper", pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    monkeypatch.setattr(processes, "subprocess", FailingPs("fails"))
    try:
        with pytest.raises(processes.ProcessTableError):
            dispatcher.run(session.request(), session.spawned)
    finally:
        monkeypatch.undo()
        leftovers += session.pids()
    time.sleep(2.0)
    # No hook of the session ever ran, and nothing it would have started exists.
    assert session.pids() == []
    assert not list(session.run.run_dir.glob("sessions/*/state/sessions/*/sentinel"))
    assert session.at_first_git is None


def test_a_put_back_root_that_cannot_be_read_starts_no_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """A directory in a root that cannot be listed starts no session.

    What it holds cannot be confirmed, before the session or after it.
    """
    session = Session(tmp_path, "sleeper", pause=0.0, wall_clock_s=60.0)
    locked = session.root / "locked"
    locked.mkdir()
    locked.chmod(0o300)  # writable and enterable, not listable
    dispatcher = session.dispatcher(monkeypatch)
    try:
        with pytest.raises(InvocationError, match="could not be read"):
            dispatcher.run(session.request(), session.spawned)
    finally:
        locked.chmod(0o700)
        leftovers += session.pids()
    assert session.at_first_git is None
    assert session.pids() == []


def test_a_root_that_cannot_be_read_after_the_stop_refuses_the_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    session = Session(tmp_path, "sleeper", pause=1.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)

    def unreadable(_record: Any) -> list[str]:  # noqa: ANN401
        raise PermissionError(13, "Permission denied", str(session.root))

    monkeypatch.setattr(dispatch, "changed_since", unreadable)
    try:
        settled = _refused_before_git(session, dispatcher)
    finally:
        leftovers += session.pids()
    assert "PermissionError" in settled["protected_unread"]


@pytest.mark.parametrize(
    ("exit_code", "decisions", "refused"),
    [
        (0, [], False),
        (2, ["put back", "refuse"], False),
        (2, ["node mismatch", "refuse"], False),
        (2, ["journal append"], False),
        (2, ["refuse"], False),
        (2, ["halt", "refuse"], True),
        (2, ["unrestorable", "refuse"], True),
        (2, ["anchor not held", "refuse"], True),
        (2, ["worktree not held", "refuse"], True),
        (2, ["withheld", "refuse"], False),
        (2, ["error"], True),
        (2, [], True),
        (1, [], True),
    ],
)
def test_what_the_check_after_the_stop_refuses(
    exit_code: int, decisions: list[str], refused: bool
) -> None:
    """Put back, or left to the readers that already handle it; else the attempt goes no further."""
    records = [{"decision": d} for d in decisions]
    assert (dispatch.sentinel_refusal(exit_code, records) is not None) is refused


@pytest.mark.parametrize(
    ("said", "session", "refused"),
    [
        (["put back", "unrestorable", "anchor not held", "refuse"], "s-1", True),
        (["anchor not held", "refuse"], "s-1", False),
        (["unrestorable", "refuse"], "s-1", False),
        (["unrestorable", "anchor not held"], "s-2", False),
        ([], "s-1", False),
    ],
)
def test_what_a_halted_sentinel_left_changed_behind_a_changed_way_refuses_after_the_stop(
    tmp_path: Path, said: list[str], session: str, refused: bool
) -> None:
    """The check after the stop only refuses again there: it compares nothing any more."""
    log = tmp_path / LOG_NAME
    lines = [{"hook": "sentinel", "session": session, "decision": d} for d in said]
    log.write_text("".join(json.dumps(line) + "\n" for line in lines) + "no record\n")
    again = json.dumps({"hook": "sentinel", "session": "s-1", "decision": "refuse"})
    script = f"open({str(log)!r}, 'a').write({again!r} + chr(10)); raise SystemExit(2)"
    check = dispatch.EndCheck(argv=(sys.executable, "-c", script), timeout_s=30.0)
    done = dispatch.check_after_stop(check, "s-1", tmp_path, {}, tmp_path)
    assert (done["exit"], done["decisions"]) == (2, ["refuse"])
    assert (done["refused"] is not None) is refused


def test_the_loop_records_each_spawn_in_its_event_log_as_the_dispatcher_reports_it(
    tmp_path: Path,
) -> None:
    """What a resume holds a process record to is written by the loop, at the spawn."""
    from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan

    from physgate.orchestrator.events import SessionSpawned, read_events
    from physgate.orchestrator.ports import SessionReport, SpawnHook

    class Spawning(FakeDispatcher):
        def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
            assert on_spawn is not None, "the loop gave the dispatcher no way to record a spawn"
            on_spawn(f"sess-{request.attempt}", 4242, "Mon Jan  1 00:00:00 2001")
            return super().run(request, on_spawn)

    class Reviewing(FakeReviewer):
        hook: SpawnHook | None = None

        def record_spawns(self, hook: SpawnHook) -> None:
            self.hook = hook

    reviewer = Reviewing()
    rig = Rig(tmp_path, dispatcher=Spawning(), reviewer=reviewer)
    loop = rig.open()
    # The loop gives its reviewers the same record of a spawn.
    assert reviewer.hook is not None
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    spawns = [e for e in read_events(tmp_path / "events.jsonl") if isinstance(e, SessionSpawned)]
    assert [(e.session_id, e.pid) for e in spawns][:1] == [("sess-1", 4242)]


def test_a_stop_that_fails_kills_the_session_s_whole_group_not_only_the_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int]
) -> None:
    """The wait cannot list the tree once the session has started a child in its group.

    The session leads a process group of its own and is this process's unreaped child, so
    its group cannot be reused: the failed stop kills that whole group, and the child that
    would write after the session is gone does not outlive the attempt.
    """
    session = Session(tmp_path, "sleeper", pause=1.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    started = session.flags / "pids"
    monkeypatch.setattr(processes, "subprocess", FailingPs("fails", started.exists))
    try:
        settled = _refused_before_git(session, dispatcher)
    finally:
        monkeypatch.undo()
        leftovers += session.pids()
    assert "the stop could not be completed" in settled["stop_unconfirmed"]
    (child,) = session.pids()
    assert _settle(lambda: started_at(child) is None, 2.0), "the session's group outlived it"
    time.sleep(2.0)
    assert sorted(p.name for p in session.root.iterdir()) == ["kept.txt"]


@pytest.mark.parametrize("mode", ["log-truncated", "log-not-object", "log-wrong-type"])
def test_a_hook_log_that_cannot_be_read_is_an_unverified_reaping_on_the_end_s_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leftovers: list[int], mode: str
) -> None:
    """Fails closed: nothing the log says of the session's reaping can be taken as none."""
    session = Session(tmp_path, mode, pause=0.0, wall_clock_s=60.0)
    dispatcher = session.dispatcher(monkeypatch)
    try:
        report: Any = dispatcher.run(session.request(), session.spawned)
    except Exception as exc:  # noqa: BLE001 - an escape is the finding
        report = exc
    finally:
        leftovers += session.pids()
    assert not isinstance(report, Exception), f"the session's end raised {report!r}"
    assert report.end.outcome == "completed", report
    assert [why for why in report.reaper_unverified if "the hook log cannot be read" in why]
    (ended,) = session.run.run_dir.glob("sessions/*/ended.json")
    recorded = json.loads(ended.read_text()).get("findings") or {}
    assert recorded.get("reaper_unverified") == list(report.reaper_unverified)
