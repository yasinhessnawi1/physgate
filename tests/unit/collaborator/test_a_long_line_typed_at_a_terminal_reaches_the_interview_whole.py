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
import subprocess
import sys
import termios
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import NamedTuple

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


class _Terminal(NamedTuple):
    """A command at a pseudo-terminal: ``ours`` types and reads, ``its`` is the command's end.

    The command's end is held open here too: the system gives a terminal that nothing has open
    its first settings again, which would hide what the command left.
    """

    command: subprocess.Popen[bytes]
    ours: int
    its: int
    said: str


@contextmanager
def _typed(program: str, data: bytes, *, until: str, locale: str) -> Iterator[_Terminal]:
    """``program`` with ``data`` typed into it once it is ready; what it said up to ``until``."""
    ours, its = pty.openpty()
    command = subprocess.Popen(
        [sys.executable, "-c", program],
        stdin=its,
        stdout=its,
        stderr=its,
        env=_environment(locale),
        # A group of its own, as a shell gives a command: macOS's line editor passes a stop
        # signal on to its whole group.
        start_new_session=True,
    )
    try:
        said, left = b"", b""
        ready = False
        deadline = time.monotonic() + WAIT_S
        while time.monotonic() < deadline and until not in said.decode(errors="replace"):
            readable, writable, _ = select.select([ours], [ours] if left else [], [], 0.1)
            if readable:
                said += os.read(ours, 65_536)
            elif command.poll() is not None:
                break
            if not ready and b"READY" in said:
                ready = True
                time.sleep(0.5)
                left = data
            elif writable:
                left = left[os.write(ours, left[:256]) :]
        yield _Terminal(command, ours, its, said.decode(errors="replace"))
    finally:
        command.kill()
        command.wait()
        os.close(its)
        os.close(ours)


@pytest.mark.parametrize("length", [7, 1_500, MAX_MESSAGE])
def test_a_line_as_long_as_the_interview_takes_arrives_whole_from_a_terminal(length: int) -> None:
    line = "å" * (length - 6) + " 0.5 A"
    with _typed(READS, line.encode() + b"\r\x04", until="OVER", locale=_utf8()) as at:
        said = at.said

    assert f"GOT {length} {length - 6} ' 0.5 A'" in said
    # The end of the input still ends the reading.
    assert "OVER" in said


def test_a_stop_signal_gives_the_terminal_back_as_it_was() -> None:
    with _typed(STOPS, b"half a li", until="half a li", locale=_utf8()) as at:
        assert "half a li" in at.said
        assert not termios.tcgetattr(at.its)[3] & termios.ICANON, "the line editor reads"
        # The letters are shown before the editor waits for the next key. A signal in between is
        # acted on only at that key, and here none comes.
        time.sleep(0.5)
        at.command.send_signal(signal.SIGTERM)
        try:
            at.command.wait(WAIT_S)
        except subprocess.TimeoutExpired:
            pytest.fail("the stop signal did not end the command")
        after = termios.tcgetattr(at.its)[3]

    assert after & termios.ICANON and after & termios.ECHO


def test_what_is_done_on_a_stop_signal_puts_back_the_echo_whatever_the_line_editor_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # macOS's line editor puts the terminal back itself; the one on Linux leaves it to the command.
    ours, its = pty.openpty()

    def stopped(*given: object) -> int:
        changed = termios.tcgetattr(its)
        changed[3] &= ~(termios.ECHO | termios.ICANON)
        termios.tcsetattr(its, termios.TCSANOW, changed)
        for on_stop in given[4:]:
            assert callable(on_stop)
            on_stop()
        return 0

    monkeypatch.setattr(cli, "_line_editor", lambda: True)
    monkeypatch.setattr(cli, "intake", stopped)
    try:
        with os.fdopen(os.dup(its)) as stdin:
            monkeypatch.setattr(sys, "stdin", stdin)
            assert cli._intake(None) == 0  # type: ignore[arg-type]
        after = termios.tcgetattr(its)[3]
    finally:
        os.close(its)
        os.close(ours)

    assert after & termios.ICANON and after & termios.ECHO


def test_a_terminal_the_line_editor_would_misread_is_read_as_it_is_and_the_limit_said() -> None:
    # In a locale that does not write UTF-8 the editor drops such a letter without a word.
    with _typed(READS, "at least 30 å\n".encode(), until="GOT 13 1 ", locale="C") as at:
        said = at.said

    assert "GOT 13 1 " in said and cli.LONG_LINES in said.replace("\r\n", "")


def test_a_pipe_is_read_as_it_comes_and_nothing_is_said_of_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    given: list[object] = []

    def takes(args: object, environ: object, typed: object, say: object) -> int:
        given.append(typed)
        return 0

    piped = io.StringIO("a line\n")
    monkeypatch.setattr(sys, "stdin", piped)
    monkeypatch.setattr(cli, "intake", takes)

    assert cli._intake(None) == 0  # type: ignore[arg-type]
    assert given == [piped] and capsys.readouterr().out == ""
