"""A long line typed at a terminal reaches the interview whole.

A terminal in its ordinary mode holds a line in a buffer of its own until the line ends: 1,024
bytes on macOS, 4,096 on Linux. A longer one never arrives, and nothing says so, while an
interview takes a line of 4,000 characters. Each row types into a real pseudo-terminal whose
other end is the command's own reading of its input, with a time limit, so a line that does not
arrive is a failed row and not a hang.
"""

from __future__ import annotations

import io
import os
import pty
import select
import signal
import sys
import termios
import time

import pytest

from physgate.collaborator import cli
from physgate.collaborator.record import MAX_MESSAGE

#: The command's reading of what is typed, with an interview that only says what it was given.
READS = """
import sys
from physgate.collaborator import cli

def intake(args, environ, typed, say, on_stop=None):
    say("READY")
    for line in typed:
        text = line.rstrip("\\n")
        say(f"GOT {len(text)} {text.count(chr(0xe5))} {ascii(text[-6:])}")
    say("OVER")
    return 0

cli.intake = intake
raise SystemExit(cli._intake(None))
"""
#: The same, inside the interview's own handling of a stop signal.
STOPS = """
import sys
from pathlib import Path
from physgate.collaborator import cli

def intake(args, environ, typed, say, on_stop=None):
    with cli.removing_on_stop(Path("/nonexistent"), on_stop):
        say("READY")
        for line in typed:
            pass
    return 0

cli.intake = intake
raise SystemExit(cli._intake(None))
"""
WAIT_S = 30.0


def _environment(locale: str) -> dict[str, str]:
    kept = {k: v for k, v in os.environ.items() if not k.startswith(("LC_", "LANG"))}
    return {**kept, "TERM": "xterm", "LC_ALL": locale}


def _utf8() -> str:
    return "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"


def _typed(program: str, data: bytes, *, until: str, locale: str) -> tuple[int, int, str]:
    """Type ``data`` into ``program`` once it is ready; its process, its terminal, what it said."""
    pid, terminal = pty.fork()
    if pid == 0:  # pragma: no cover - the other process
        os.execve(sys.executable, [sys.executable, "-c", program], _environment(locale))
    said, left = b"", b""
    ready = False
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline and until not in said.decode(errors="replace"):
        readable, writable, _ = select.select([terminal], [terminal] if left else [], [], 0.1)
        if readable:
            try:
                said += os.read(terminal, 65_536)
            except OSError:
                break
        if not ready and b"READY" in said:
            ready = True
            time.sleep(0.5)
            left = data
        elif writable:
            left = left[os.write(terminal, left[:256]) :]
    return pid, terminal, said.decode(errors="replace")


def _ended(pid: int, terminal: int) -> None:
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    os.close(terminal)


@pytest.mark.parametrize("length", [7, 1_500, MAX_MESSAGE])
def test_a_line_as_long_as_the_interview_takes_arrives_whole_from_a_terminal(length: int) -> None:
    line = "å" * (length - 6) + " 0.5 A"
    pid, terminal, said = _typed(READS, line.encode() + b"\r\x04", until="OVER", locale=_utf8())
    _ended(pid, terminal)

    assert f"GOT {length} {length - 6} ' 0.5 A'" in said
    # The end of the input still ends the reading.
    assert "OVER" in said


def test_a_stop_signal_gives_the_terminal_back_as_it_was() -> None:
    pid, terminal, said = _typed(STOPS, b"half a li", until="half a li", locale=_utf8())
    try:
        assert "half a li" in said
        deadline = time.monotonic() + WAIT_S
        while termios.tcgetattr(terminal)[3] & termios.ICANON and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not termios.tcgetattr(terminal)[3] & termios.ICANON, "the line editor reads"
        os.kill(pid, signal.SIGTERM)
        while os.waitpid(pid, os.WNOHANG) == (0, 0):
            assert time.monotonic() < deadline, "the stop signal did not end it"
            select.select([terminal], [], [], 0.05)
        after = termios.tcgetattr(terminal)[3]
    finally:
        os.close(terminal)

    assert after & termios.ICANON and after & termios.ECHO


def test_a_terminal_the_line_editor_would_misread_is_read_as_it_is_and_the_limit_said() -> None:
    # In a locale that does not write UTF-8 the editor drops the degree sign without a word.
    pid, terminal, said = _typed(READS, "at least 30 å\n".encode(), until="GOT", locale="C")
    _ended(pid, terminal)

    assert "GOT 13 1 " in said and cli.LONG_LINES in said.replace("\r\n", "")


def test_a_pipe_is_read_as_it_comes_and_nothing_is_said_of_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    given: list[object] = []
    piped = io.StringIO("a line\n")
    monkeypatch.setattr(sys, "stdin", piped)
    monkeypatch.setattr(cli, "intake", lambda args, environ, typed, say: given.append(typed) or 0)

    assert cli._intake(None) == 0  # type: ignore[arg-type]
    assert given == [piped] and capsys.readouterr().out == ""
