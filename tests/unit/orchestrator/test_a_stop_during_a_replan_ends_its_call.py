"""A stop signal while a restart's re-plan call runs ends the call, as it ends a role session.

``restart-role --replan`` makes its one call under the run's stop-signal guard. The call's
process leads a process group of its own and is held for the stop as every role session is
(``stop_signals.track``): a SIGTERM, an interrupt or a hang-up that lands while it runs ends it
and its group, removes its login file, says on its one line that the session is gone, and the
command ends by the signal. The call is then recorded as a killed call is: its directory is
there with no ``restart_replanned`` line, which spends the restart's re-plan, and the next
command finds nothing of it to stop or remove.

The call is the re-plan's real invoke, made by a stand-in command process
(``replan_stop_child.py``); its binary is a fake that runs until it is stopped. No model is asked.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from test_a_person_s_restart_may_re_plan_its_module_once import Endpoint, _rejected, _replan, _store

from physgate.orchestrator import held_call, replan
from physgate.orchestrator.credentials import LOGIN_FILE
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.processes import started_at
from physgate.orchestrator.stop_signals import remove_left_credentials

HERE = Path(__file__).parent
CHILD = HERE / "replan_stop_child.py"
#: The fake binary: it says its pid, then runs until it is stopped, answering nothing.
FAKE = """#!{python}
import os, sys, time
sys.stdin.read()
open({pid!r}, "w").write(str(os.getpid()))
time.sleep(120)
"""


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_stop_during_the_replan_call_ends_it_and_spends_the_replan(
    tmp_path: Path, signum: int
) -> None:
    rig = _rejected(tmp_path / "run", auth="subscription")
    events = (rig.run_dir / "events.jsonl").read_bytes()
    pid_file = tmp_path / "call.pid"
    fake = tmp_path / "fake-claude"
    fake.write_text(FAKE.format(python=sys.executable, pid=str(pid_file)))
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC")}
    # The suite's helpers, where this process finds them.
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    log = tmp_path / "child.out"
    workdir = replan.call_dir(rig.run_dir, "s2", 1)
    pid: int | None = None
    with log.open("wb") as out:
        child = subprocess.Popen(
            [sys.executable, str(CHILD), str(rig.run_dir), str(fake)],
            cwd=HERE,
            env=env,
            stdout=out,
            stderr=out,
        )
        try:
            deadline = time.monotonic() + 60
            while not (pid_file.exists() and pid_file.read_text()):
                assert child.poll() is None, log.read_text(errors="replace")
                assert time.monotonic() < deadline, "the call never started"
                time.sleep(0.05)
            pid = int(pid_file.read_text())
            begun = started_at(pid)
            assert begun is not None
            # The call runs with its login on disk, leading a process group of its own.
            assert (workdir / "config" / LOGIN_FILE).exists()
            assert os.getpgid(pid) == pid

            child.send_signal(signum)
            try:
                code = child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                raise AssertionError("the command did not end on its stop signal") from None
            said = log.read_text(errors="replace")
            # The call is gone, by the time the command is.
            assert started_at(pid) != begun, f"the re-plan's call was left running\n{said}"
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            if pid is not None:
                with contextlib.suppress(OSError):
                    os.killpg(pid, signal.SIGKILL)

    # The command ended by the signal, after its one line saying the session is gone.
    assert code == -signum, said
    (line,) = [json.loads(one) for one in said.splitlines() if one.startswith("{")]
    assert line["stopped_by"] == signal.Signals(signum).name
    assert (line["sessions_gone"], line["sessions_alive"]) == (1, 0)
    assert line["credentials"] == "removed"
    # Its login is removed, and nothing of it is written in the run's log.
    assert not (workdir / "config" / LOGIN_FILE).exists()
    assert (rig.run_dir / "events.jsonl").read_bytes() == events
    # Recorded as a killed call is: its directory is there, which spends the re-plan, and the
    # next command finds nothing of it to stop or remove.
    assert workdir.is_dir()
    cleared = remove_left_credentials(rig.run_dir)
    assert os.path.relpath(workdir, rig.run_dir) not in cleared
    with pytest.raises(RunStateError, match="spends it"):
        _replan(rig, _store(rig), Endpoint())


#: A binary that starts a child in its own group, says both pids, and runs until it is stopped.
FAMILY = """#!{python}
import os, subprocess, sys, time
sys.stdin.read()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
open({pid!r}, "w").write(f"{{os.getpid()}} {{child.pid}}")
time.sleep(120)
"""


@pytest.mark.parametrize("run", [replan._run, held_call.run_to_end], ids=["re-plan", "one turn"])
def test_a_call_stopped_at_its_clock_leaves_nothing_of_its_group_running(
    tmp_path: Path, run: Callable[..., tuple[str, int | None, bool]]
) -> None:
    pid_file = tmp_path / "call.pid"
    fake = tmp_path / "fake-claude"
    fake.write_text(FAMILY.format(python=sys.executable, pid=str(pid_file)))
    fake.chmod(0o755)
    (tmp_path / "config").mkdir()
    pids: list[int] = []
    try:
        stdout, code, timed_out = run(
            [str(fake)],
            cwd=tmp_path,
            env={"PATH": "/usr/bin:/bin"},
            prompt="the prompt\n",
            timeout=3.0,
            login_dir=tmp_path / "config",
        )
        pids = [int(p) for p in pid_file.read_text().split()]
        assert (stdout, code, timed_out) == ("", None, True)
        assert len(pids) == 2
        # Its group was killed before it returned; a child it left is reaped by init a moment on.
        deadline = time.monotonic() + 10
        while any(started_at(p) is not None for p in pids):
            assert time.monotonic() < deadline, "a process of the call was left running"
            time.sleep(0.05)
    finally:
        for p in pids:
            with contextlib.suppress(OSError):
                os.kill(p, signal.SIGKILL)
