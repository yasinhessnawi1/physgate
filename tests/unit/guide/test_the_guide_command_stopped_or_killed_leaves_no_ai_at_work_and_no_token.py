"""A stopped guide command ends the AI it asked, and a token a kill left goes at the next start.

The command is the real one in a process of its own, with its real call. Only the binary is a
stand-in, which says its pid and runs until it is stopped. No model is asked, and the credential
is a dummy.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import whole_run_rig as whole

from physgate.orchestrator.processes import started_at

DUMMY = "sk-ant-oat-dummy-not-a-credential"
BINARY = """#!{python}
import os, sys, time
if "--version" in sys.argv:
    print("2.1.322 (Claude Code)")
    sys.exit()
sys.stdin.read()
open({pid!r}, "w").write(str(os.getpid()))
time.sleep(120)
"""
COMMAND = "import sys; from physgate.cli import main; sys.exit(main(sys.argv[1:]))"


class _Asked:
    """The command over a run, and what is known of the AI it asked."""

    def __init__(self, root: Path) -> None:
        self.root, self.run_dir = root, whole.plant(root)
        self.pid_file = root / "ai.pid"
        binary = root / "binary"
        binary.write_text(BINARY.format(python=sys.executable, pid=str(self.pid_file)))
        binary.chmod(0o755)
        (root / "guide-work").mkdir()
        self.env = {
            k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "CLAUDE"))
        }
        self.env |= {"PHYSGATE_CLAUDE_BIN": str(binary), "CLAUDE_CODE_OAUTH_TOKEN": DUMMY}

    def start(self, name: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [sys.executable, "-c", COMMAND, "build-guide", "write", "--auth", "subscription",
             "--run-dir", str(self.run_dir), "--work-dir", str(self.root / "guide-work" / name),
             "--tokens", "100000", "--seed", "7"],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )  # fmt: skip

    def ai(self, command: subprocess.Popen[str]) -> int:
        deadline = time.monotonic() + 60
        while not (self.pid_file.exists() and self.pid_file.read_text()):
            assert command.poll() is None, command.communicate()[0]
            assert time.monotonic() < deadline, "the AI was never asked"
            time.sleep(0.05)
        return int(self.pid_file.read_text())

    def tokens(self) -> list[Path]:
        held = (one for one in (self.root / "guide-work").rglob("*") if one.is_file())
        return [one for one in held if DUMMY.encode() in one.read_bytes()]


@pytest.fixture(name="asked")
def _asked(tmp_path: Path) -> _Asked:
    return _Asked(tmp_path)


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_stop_ends_the_ai_and_removes_its_token(asked: _Asked, signum: int) -> None:
    command = asked.start("one")
    ai = asked.ai(command)
    try:
        assert started_at(ai) is not None
        assert os.getpgid(ai) == ai
        assert asked.tokens()
        command.send_signal(signum)
        said = command.communicate(timeout=60)[0]
        assert started_at(ai) is None, said
        assert asked.tokens() == []
        assert DUMMY not in said
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(ai, signal.SIGKILL)
        command.kill()


def test_a_token_that_a_killed_command_left_goes_at_the_next_start(asked: _Asked) -> None:
    command = asked.start("one")
    ai = asked.ai(command)
    try:
        command.kill()
        command.communicate(timeout=60)
        assert asked.tokens()
        # The first one's time is not up, so the second is refused: the token is gone all the same.
        second = asked.start("two")
        said = second.communicate(timeout=60)[0]
        assert second.returncode == 2
        assert "another writer" in said
        assert asked.tokens() == []
        assert started_at(ai) is None
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(ai, signal.SIGKILL)
