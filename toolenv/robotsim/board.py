"""The simulated board as a program of its own, stepped through two pipes and never trusted.

``avrsim step`` is asked one line at a time and answers one line at a time. Every wait for it is
bounded in time and every line in size, and an answer is checked before it is used: a board that
hangs, talks without end or answers nonsense ends the run with its reason and is not a crash.

It imports nothing of the harness.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import select
import subprocess
import sys
import tempfile
import time
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from quantities import RobotError  # noqa: E402 - the line above finds it

AVRSIM = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "avrsim", "bin", "avrsim"
)
#: How long one answer may take: a millisecond of the chip takes about one, so only a board that
#: has stopped answering takes this long, on however busy a machine.
ANSWER_S = 60.0
#: The longest line taken; the last one lists every reset of the run.
MAX_LINE = 1 << 20
_CHUNK = 1 << 16
_STATES = ("standby", "off", "forward", "reverse", "brake")


class BoardError(Exception):
    """The simulated board stopped answering as one, with why; the run ends there."""


class Board:
    """The compiled firmware on the simulated board."""

    def __init__(
        self, elf: str, setup: dict[str, Any], avrsim: str = AVRSIM, answer_s: float = ANSWER_S
    ) -> None:
        """Start the simulator on ``elf`` with ``setup`` (its setup.js).

        Raises:
            RobotError: The simulator refuses the firmware or the setup, and says why.
            BoardError: It does not answer as a simulator does.
        """
        self._answer_s = answer_s
        self._held = bytearray()
        self._watched = [entry["symbol"] for entry in setup["watch"]]
        self._folder = tempfile.TemporaryDirectory(prefix="robotsim-")
        path = os.path.join(self._folder.name, "setup.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(setup, file)
        with open(os.path.join(self._folder.name, "stderr"), "wb") as errors:
            self._process = subprocess.Popen(
                [avrsim, "step", "--elf", os.path.abspath(elf), "--setup", path],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, cwd="/", bufsize=0,
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )  # fmt: skip
        try:
            header = self._answer("header")
        except BoardError as error:
            refused = self._process.poll() == 2
            self.close()
            if refused:
                raise RobotError(str(error)) from None
            raise
        self.header = {name: value for name, value in header.items() if name != "type"}

    def _line(self) -> bytes:
        """The next whole line, within the time and the size a board may take."""
        assert self._process.stdout is not None
        pipe = self._process.stdout.fileno()
        until = time.monotonic() + self._answer_s
        while (at := self._held.find(b"\n")) < 0:
            if len(self._held) > MAX_LINE:
                raise BoardError(f"the simulated board sent a line longer than {MAX_LINE} bytes")
            left = until - time.monotonic()
            if left <= 0 or not select.select([pipe], [], [], left)[0]:
                raise BoardError(f"the simulated board gave no answer in {self._answer_s:g} s")
            chunk = os.read(pipe, _CHUNK)
            if not chunk:
                raise BoardError(f"the simulated board stopped: {self._last_words()}")
            self._held += chunk
        line = bytes(self._held[:at])
        del self._held[: at + 1]
        return line

    def _last_words(self) -> str:
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(timeout=self._answer_s)
        with open(os.path.join(self._folder.name, "stderr"), "rb") as file:
            return file.read(2000).decode("utf-8", "replace").strip() or "it said nothing"

    def _answer(self, kind: str) -> dict[str, Any]:
        line = self._line()
        try:
            found = json.loads(line)
        except (ValueError, RecursionError):
            raise BoardError("the simulated board answered something that is not JSON") from None
        if not isinstance(found, dict) or found.get("type") != kind:
            raise BoardError(f"the simulated board answered no {kind}")
        return found

    def step(self, inputs: dict[str, Any]) -> dict[str, Any]:
        """One millisecond on ``inputs``."""
        assert self._process.stdin is not None
        # A board that has stopped says why on its own; the broken pipe says less.
        with contextlib.suppress(BrokenPipeError):
            self._process.stdin.write(json.dumps(inputs).encode("ascii") + b"\n")
        found = self._answer("step")
        wrong = _wrong(found, self._watched)
        if wrong:
            raise BoardError(f"the simulated board's answer to a step has {wrong}")
        return found

    def finish(self) -> dict[str, Any]:
        """End the run; what it can stand behind."""
        assert self._process.stdin is not None
        with contextlib.suppress(BrokenPipeError):
            self._process.stdin.close()
        found = self._answer("end")
        resets, end = found.get("resets"), found.get("evidence_end")
        if (
            not (isinstance(resets, list) and all(isinstance(r, dict) for r in resets))
            or not isinstance(found.get("steps"), int)
            or not (end is None or isinstance(end, dict))
            or not isinstance(found.get("unmodelled"), dict)
            or not all(
                isinstance(found.get(f"{what}_evaluable"), bool)
                and isinstance(found.get(f"{what}_not_evaluable_because"), list)
                for what in ("timing", "behaviour")
            )
        ):
            raise BoardError("the simulated board's account of the run is not one")
        return found

    def close(self) -> None:
        """Stop the simulator, if it still runs."""
        if self._process.poll() is None:
            self._process.kill()
            self._process.wait()
        for pipe in (self._process.stdin, self._process.stdout):
            if pipe is not None:
                with contextlib.suppress(BrokenPipeError):
                    pipe.close()
        self._folder.cleanup()


def not_modelled(end: dict[str, Any]) -> list[str]:
    """What the firmware used that the simulated board does not model, by the board's names.

    Every use counts, also one the board says has no effect. A board that cannot stand behind the
    firmware's times or behaviour and names no use for it is not taken for one that can.
    """
    named = {*end["unmodelled"]}
    for what in ("timing", "behaviour"):
        named |= {str(why) for why in end[f"{what}_not_evaluable_because"]}
        if not end[f"{what}_evaluable"] and not named:
            named.add("something it does not name")
    return sorted(named)


def _wrong(step: dict[str, Any], watched: list[str]) -> str | None:
    """What of a step's answer cannot be used; None where all of it can."""
    driver = step.get("driver")
    for channel in ("a", "b"):
        shares = driver.get(channel) if isinstance(driver, dict) else None
        if not isinstance(shares, dict) or not all(
            _number(shares.get(state)) and 0 <= shares[state] <= 1 + 1e-9 for state in _STATES
        ):
            return f"no shares of the driver's channel {channel}"
    if not all(isinstance(step.get(name), int) for name in ("resets", "imu_reads")):
        return "no count of the resets or of the sensor's readings"
    if "evidence_end" not in step or not isinstance(step["evidence_end"], dict | None):
        return "no word on its evidence"
    seen = step.get("watch", {})
    if not isinstance(seen, dict) or not all(_number(seen.get(symbol)) for symbol in watched):
        return "not every watched variable"
    return None


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
