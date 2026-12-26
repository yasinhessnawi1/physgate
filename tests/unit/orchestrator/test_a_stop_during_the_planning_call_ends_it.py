"""A stop signal while the decomposition's call runs ends the call, as it ends a role session.

The planning call leads a process group of its own and is held for the run's stop, so a SIGTERM,
an interrupt or a hang-up ends it, removes its login file and says that its session is gone.
Before, the stop said no session lived while the call ran on. A call stopped at its clock leaves
nothing of its group running, and what it had written is kept.

The binary is a script that runs until it is stopped. No model is asked, and the login is a dummy.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

import physgate.orchestrator.decompose as decompose
from physgate.orchestrator.credentials import LOGIN_FILE
from physgate.orchestrator.processes import started_at

#: The stand-in binary: it starts a child, says both pids, writes a line and runs until stopped.
BINARY = """#!{python}
import os, subprocess, sys, time
sys.stdin.read()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print("half a stream", flush=True)
with open({pids!r} + ".new", "w") as out:
    out.write(f"{{os.getpid()}} {{child.pid}}")
os.rename({pids!r} + ".new", {pids!r})
time.sleep(120)
"""
#: The command: the planning call under the run's stop guard, as ``decompose`` makes it.
CHILD = """
import signal, sys
from pathlib import Path
from orch_helpers import make_config
import physgate.orchestrator.decompose as decompose
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.stop_signals import on_stop_signals
signal.signal(signal.SIGTERM, signal.SIG_DFL)
signal.signal(signal.SIGINT, signal.default_int_handler)
signal.signal(signal.SIGHUP, signal.SIG_DFL)
config = make_config(auth="subscription")
decompose.claude_binary = lambda: sys.argv[1]
decompose.binary_version = lambda binary=None: config.claude_version
with on_stop_signals():
    decompose.call("Build a robot.", config=config, workdir=Path(sys.argv[2]), base_url=None,
                   credential=Credential(mode="subscription", secret="sk-ant-oat-dummy"))
"""


def _binary(tmp_path: Path) -> tuple[Path, Path]:
    pids, script = tmp_path / "pids", tmp_path / "fake-claude"
    script.write_text(BINARY.format(python=sys.executable, pids=str(pids)))
    script.chmod(0o755)
    return script, pids


def _still_running(pids: list[int], within: float = 10.0) -> list[int]:
    """Which of ``pids`` run after ``within`` seconds: a killed child is reaped a moment on."""
    deadline = time.monotonic() + within
    while (left := [p for p in pids if started_at(p) is not None]) and time.monotonic() < deadline:
        time.sleep(0.05)
    return left


def _clean(pids: list[int]) -> None:
    for pid in pids:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_stop_during_the_planning_call_ends_it_and_removes_its_login(
    tmp_path: Path, signum: signal.Signals
) -> None:
    script, pids_file = _binary(tmp_path)
    workdir, log = tmp_path / "call", tmp_path / "child.out"
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC")}
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    pids: list[int] = []
    with log.open("wb") as out:
        child = subprocess.Popen(
            [sys.executable, "-c", CHILD, str(script), str(workdir)],
            cwd=Path(__file__).parent,
            env=env,
            stdout=out,
            stderr=out,
        )
        try:
            deadline = time.monotonic() + 60
            while not pids_file.exists():
                assert child.poll() is None, log.read_text(errors="replace")
                assert time.monotonic() < deadline, "the call never started"
                time.sleep(0.05)
            pids = [int(p) for p in pids_file.read_text().split()]
            assert (workdir / "config" / LOGIN_FILE).exists()
            child.send_signal(signum)
            code = child.wait(timeout=60)
            said = log.read_text(errors="replace")
            assert _still_running(pids) == [], said
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            _clean(pids)
    assert code == -signum, said
    (line,) = [json.loads(one) for one in said.splitlines() if one.startswith("{")]
    assert (line["sessions_gone"], line["sessions_alive"]) == (1, 0)
    assert line["credentials"] == "removed"
    assert not (workdir / "config" / LOGIN_FILE).exists()


@pytest.mark.parametrize("ended_by", ["its clock", "an interrupt"])
def test_a_call_that_is_not_waited_for_leaves_nothing_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ended_by: str
) -> None:
    script, pids_file = _binary(tmp_path)
    if ended_by == "an interrupt":
        real: Any = subprocess.Popen.communicate

        def interrupted(self: subprocess.Popen[str], *args: object, **_kw: object) -> object:
            with pytest.raises(subprocess.TimeoutExpired):
                real(self, args[0], timeout=3.0)
            raise KeyboardInterrupt

        monkeypatch.setattr(subprocess.Popen, "communicate", interrupted)
    (tmp_path / "config").mkdir()
    pids: list[int] = []
    try:
        with pytest.raises((subprocess.TimeoutExpired, KeyboardInterrupt)) as stopped:
            decompose.run_call(
                [str(script)],
                cwd=tmp_path,
                env={"PATH": "/usr/bin:/bin"},
                input="the prompt\n",
                timeout=3.0,
                login_dir=tmp_path / "config",
            )
        monkeypatch.undo()
        pids = [int(p) for p in pids_file.read_text().split()]
        assert len(pids) == 2 and _still_running(pids) == []
    finally:
        _clean(pids)
    if ended_by == "its clock":
        assert isinstance(stopped.value, subprocess.TimeoutExpired)
        # What it had written is kept, as text.
        assert decompose.partial_output(stopped.value) == "half a stream\n"
