r"""A robot simulated together with its real compiled firmware, a millisecond at a time.

The firmware runs instruction by instruction on the simulated chip (``avrsim step``); the robot
moves in MuJoCo (:mod:`machine`). Each millisecond the chip is given what the inertial sensor,
the encoders and the pack's divider read, and the robot is given what the motor driver did with
the pins the netlist says it is on. The robot is held still at its starting tilt, as in a hand,
until the firmware first has the driver hold or drive a motor, or has kept it awake for a tenth
of a second through its standby pin, and is let go there.

Run on the tool environment's interpreter::

    python -B -I loop.py --robot robot.json --netlist wiring.net --elf firmware.elf \
        --seconds 10 --tilt-deg 2 --push 3,1.05 --trace run.jsonl

It prints one JSON object: what was measured in the simulation, each number with its unit, what
was assumed, and what is not shown. It gives no verdict, and everything in it is simulated: a
result here advises a person and proves nothing of the built robot. It imports nothing of the
harness.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import mujoco

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import SIDES, Robot, read_robot  # noqa: E402 - the line above finds it
from machine import Machine  # noqa: E402
from quantities import MAX_BYTES, RobotError  # noqa: E402
from wiring import read_wiring  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
AVRSIM = os.path.join(os.path.dirname(HERE), "avrsim", "bin", "avrsim")
MAX_SECONDS = 600.0
#: How long at the end "at the end" is.
LAST_S = 1.0
ANSWER_S = 60.0
#: Held level, a firmware may have nothing to command, so a driver it has kept awake this long
#: is let go too; not one tied awake, which says nothing of the firmware.
AWAKE_MS = 100
NEVER_LET_GO = (
    "the firmware never drove or held a motor, so the robot was held throughout and nothing of "
    "its motion was measured"
)
NOT_SHOWN = (
    "which way a motor turns on red positive, which encoder channel leads and how the inertial "
    "sensor is mounted, where the design does not say: a run holds for the assumed way only, and "
    "a bench check settles it",
    "uneven or soft floors, and the flex of the frame, tyres and gears",
    "the rotor's spin added to the body's own (the cross term of its inertia through the gear)",
    "the motors' inductance and heating; the driver's current limit and thermal shutdown",
    "the pack's discharge: its voltage sags with current and does not fall with time",
    "the supply wiring, the switch and the fuse, which the netlist reader does not check",
)


@dataclass(frozen=True)
class Push:
    """A push ``at_s`` seconds after the robot is let go, sized by the tilt rate it gives.

    With ``tilt_only`` the tilt rate changes and the wheels' rate does not; otherwise it is a
    horizontal impulse at the body's centre of mass, which moves both.
    """

    at_s: float
    tilt_rate: float
    tilt_only: bool = False


class Firmware:
    """The compiled firmware on the simulated board, stepped through its two pipes."""

    def __init__(self, elf: str, setup: dict[str, Any], avrsim: str = AVRSIM) -> None:
        """Start the simulator on ``elf`` with ``setup`` (its setup.js)."""
        self._folder = tempfile.TemporaryDirectory(prefix="robotsim-")
        path = os.path.join(self._folder.name, "setup.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(setup, file)
        with open(os.path.join(self._folder.name, "stderr"), "wb") as errors:
            self._process = subprocess.Popen(
                [avrsim, "step", "--elf", os.path.abspath(elf), "--setup", path],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, cwd="/",
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )  # fmt: skip
        self.header = self._answer("header")

    def _answer(self, kind: str) -> dict[str, Any]:
        assert self._process.stdout is not None
        line = self._process.stdout.readline()
        if not line.endswith(b"\n"):
            self._process.wait(timeout=ANSWER_S)
            with open(os.path.join(self._folder.name, "stderr"), "rb") as file:
                said = file.read(2000).decode("utf-8", "replace").strip()
            self.close()
            raise RobotError(f"the simulated board stopped: {said or 'it said nothing'}")
        found = json.loads(line)
        if not isinstance(found, dict) or found.get("type") != kind:
            raise RobotError(f"the simulated board answered no {kind}")
        return found

    def step(self, inputs: dict[str, Any]) -> dict[str, Any]:
        """One millisecond on ``inputs``."""
        assert self._process.stdin is not None
        # A board that has stopped says why on its own; the broken pipe says less.
        with contextlib.suppress(BrokenPipeError):
            self._process.stdin.write(json.dumps(inputs).encode("ascii") + b"\n")
            self._process.stdin.flush()
        return self._answer("step")

    def finish(self) -> dict[str, Any]:
        """End the run; what it can stand behind."""
        assert self._process.stdin is not None
        with contextlib.suppress(BrokenPipeError):
            self._process.stdin.close()
        found = self._answer("end")
        self._process.wait(timeout=ANSWER_S)
        self.close()
        return found

    def close(self) -> None:
        """Stop the simulator, if it still runs."""
        if self._process.poll() is None:
            self._process.kill()
            self._process.wait(timeout=ANSWER_S)
        for pipe in (self._process.stdin, self._process.stdout):
            if pipe is not None:
                with contextlib.suppress(BrokenPipeError):
                    pipe.close()
        self._folder.cleanup()


def board_setup(
    robot: Robot, wiring: dict[str, Any], watch: list[dict[str, str]]
) -> tuple[dict[str, Any], dict[str, float]]:
    """The simulator's setup, and the steady voltage of each analog input but the pack's."""
    analog, steady = {}, {}
    given = dict(robot.analog)
    for net, port in wiring["analog_nets"].items():
        if net == "pack":
            analog["pack"] = port
            continue
        if net not in given:
            raise RobotError(f"the description gives the analog net {net} no voltage")
        name = f"input_{port.lower()}"
        analog[name], steady[name] = port, given.pop(net)
    if given:
        raise RobotError(f"the netlist has no analog net {', '.join(sorted(given))}")
    setup = {"avrsim_step": 1, "board": "arduino_micro", **wiring["setup"]}
    return {**setup, "analog": analog, "watch": watch}, steady


def driven_and_closed(
    driver: dict[str, dict[str, float]], wiring: dict[str, Any]
) -> tuple[dict[str, float], dict[str, float]]:
    """By side, the driver's shares as :func:`machine.currents` takes them."""
    driven, closed = {}, {}
    for side in SIDES:
        shares = driver[wiring["channel"][side]]
        driven[side] = wiring["polarity"][side] * (shares["forward"] - shares["reverse"])
        closed[side] = shares["forward"] + shares["reverse"] + shares["brake"]
    return driven, closed


def simulate(
    robot: Robot,
    wiring: dict[str, Any],
    elf: str,
    seconds: float,
    *,
    tilt: float = 0.0,
    pushes: tuple[Push, ...] = (),
    watch: tuple[tuple[str, str], ...] = (),
    record: Callable[[dict[str, Any]], None] = lambda row: None,
    avrsim: str = AVRSIM,
) -> dict[str, Any]:
    """Run the robot with its firmware for ``seconds`` of board time from power-on.

    Args:
        robot: The robot (:func:`body.read_robot`).
        wiring: Its wiring (:func:`wiring.read_wiring`).
        elf: The compiled firmware.
        seconds: How long, the firmware's start included.
        tilt: The tilt it is held at until it is let go, in radians.
        pushes: What is done to it after that.
        watch: Variables of the firmware to record: (symbol, type).
        record: Called with each millisecond's row.
        avrsim: The simulator's launcher.

    Returns:
        The measurements, each with its unit.
    """
    if not 0 < seconds <= MAX_SECONDS:
        raise RobotError(f"a run lasts more than 0 and at most {MAX_SECONDS} s")
    setup, steady = board_setup(robot, wiring, [{"symbol": s, "type": t} for s, t in watch])
    machine = Machine(robot, tilt)
    waiting = sorted(pushes, key=lambda push: push.at_s)
    steps = round(seconds * 1000)
    released: int | None = None
    awake_ms = 0
    asleep_again: int | None = None
    fell: tuple[int, list[str]] | None = None
    peak = 0.0
    last: list[float] = []
    most_current, least_pack = 0.0, robot.battery.voltage
    firmware = Firmware(elf, setup, avrsim)
    started = time.perf_counter()
    try:
        for step in range(steps):
            if released is not None:
                while waiting and step >= released + round(waiting[0].at_s * 1000):
                    push = waiting.pop(0)
                    (machine.spin_body if push.tilt_only else machine.push)(push.tilt_rate)
            accel, gyro = machine.imu_held() if released is None else machine.imu()
            volts = dict(steady)
            if "pack" in setup["analog"]:
                volts["pack"] = min(5.5, machine.pack_voltage * wiring["pack_share"])
            answer = firmware.step(
                {"accel_g": accel, "gyro_dps": gyro, "counts": machine.counts(), "analog_v": volts}
            )
            shares = [answer["driver"][channel] for channel in ("a", "b")]
            awake = any(s["standby"] < 1 for s in shares)
            awake_ms = awake_ms + 1 if awake and setup["driver"]["stby"] != "high" else 0
            acts = any(s["standby"] + s["off"] < 1 for s in shares)
            if released is None and (acts or awake_ms >= AWAKE_MS):
                released = step
            if released is not None:
                machine.advance(*driven_and_closed(answer["driver"], wiring))
                tilted = machine.tilt()
                peak = max(peak, abs(tilted))
                last.append(tilted)
                if len(last) > LAST_S * 1000:
                    last.pop(0)
                if not awake and asleep_again is None:
                    asleep_again = step
                touching = machine.touching()
                if touching and fell is None:
                    fell = (step, touching)
                most_current = max(most_current, *map(abs, machine.current))
                least_pack = min(least_pack, machine.pack_voltage)
            record(_row(step, released is not None, machine, answer))
            if answer["evidence_end"] is not None:
                break
        end = firmware.finish()
    finally:
        firmware.close()
    wall = time.perf_counter() - started

    let_go = released is not None

    def since(step: int | None) -> dict[str, Any] | None:
        if step is None or released is None:
            return None
        return {"value": (step - released) / 1000, "unit": "s"}

    return {
        **({} if let_go else {"note": NEVER_LET_GO}),
        "let_go_after_power_on": (
            None if released is None else {"value": released / 1000, "unit": "s"}
        ),
        "largest_tilt": {"value": math.degrees(peak), "unit": "deg"} if let_go else None,
        "tilt_in_the_last_second": (
            None
            if len(last) < LAST_S * 1000
            else {"value": [math.degrees(min(last)), math.degrees(max(last))], "unit": "deg"}
        ),
        "body_first_touched_the_floor": (
            None if fell is None else {**(since(fell[0]) or {}), "shapes": fell[1]}
        ),
        "driver_first_put_to_sleep": since(asleep_again),
        "travelled": {"value": float(machine.data.qpos[0]), "unit": "m"} if let_go else None,
        "turned": {"value": math.degrees(machine.heading()), "unit": "deg"} if let_go else None,
        "largest_motor_current": {"value": most_current, "unit": "A"} if let_go else None,
        "least_pack_voltage": {"value": least_pack, "unit": "V"} if let_go else None,
        "simulated_time": {"value": end["steps"] / 1000, "unit": "s"},
        "wall_time": {"value": wall, "unit": "s"},
        "board": {**{k: v for k, v in firmware.header.items() if k != "type"}, "end": end},
    }


#: The unit of each number in a trace row; the header line carries it.
ROW_UNITS = {
    "t": "s", "tilt": "deg", "tilt_rate": "deg/s", "x": "m", "y": "m", "heading": "deg",
    "shaft_rate": "rad/s", "current": "A", "pack": "V", "counts": "1", "driver": "1",
}  # fmt: skip


def _row(step: int, released: bool, machine: Machine, answer: dict[str, Any]) -> dict[str, Any]:
    row = {
        "t": (step + 1) / 1000,
        "released": released,
        "tilt": math.degrees(machine.tilt()),
        "tilt_rate": math.degrees(machine.tilt_rate()),
        "x": float(machine.data.qpos[0]),
        "y": float(machine.data.qpos[1]),
        "heading": math.degrees(machine.heading()),
        "shaft_rate": [float(machine.data.qvel[at]) for at in machine.shaft_rate],
        "current": [float(i) for i in machine.current],
        "pack": machine.pack_voltage,
        "counts": machine.counts(),
        "touching": machine.touching(),
        "driver": answer["driver"],
        "resets": answer["resets"],
    }
    if "watch" in answer:
        row["firmware_says"] = answer["watch"]
    return row


def _digest(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read(MAX_BYTES)).hexdigest()


def _pair(text: str) -> tuple[float, float]:
    at, rate = (float(part) for part in text.split(","))
    if not (math.isfinite(at) and math.isfinite(rate) and at >= 0):
        raise ValueError(text)
    return at, rate


def _setting(text: str) -> tuple[str, float]:
    name, value = text.rsplit("=", 1)
    return name, float(value)


def _symbol(text: str) -> tuple[str, str]:
    symbol, kind = text.rsplit(":", 1)
    return symbol, kind


def main(argv: list[str]) -> int:
    """Run from the command line; 0 done, 2 refused."""
    parser = argparse.ArgumentParser(prog="loop.py", description="simulate a balancing robot")
    parser.add_argument("--robot", required=True, help="the robot's description (JSON)")
    parser.add_argument("--netlist", required=True, help="KiCad's netlist of its wiring")
    parser.add_argument("--elf", required=True, help="its compiled firmware")
    parser.add_argument("--seconds", required=True, type=float)
    parser.add_argument("--tilt-deg", type=float, default=0.0, help="the tilt it is let go at")
    parser.add_argument(
        "--push", type=_pair, action="append", default=[], metavar="AT_S,RAD_S",
        help="an impulse at the body's centre of mass, by the tilt rate it gives",
    )  # fmt: skip
    parser.add_argument(
        "--spin", type=_pair, action="append", default=[], metavar="AT_S,RAD_S",
        help="a change of the tilt rate alone",
    )  # fmt: skip
    parser.add_argument(
        "--assume", type=_setting, action="append", default=[], metavar="NAME=VALUE",
        help="an assumed number's other value, in its own unit and range",
    )  # fmt: skip
    parser.add_argument(
        "--watch", type=_symbol, action="append", default=[], metavar="SYMBOL:TYPE",
        help="a variable of the firmware to record",
    )  # fmt: skip
    parser.add_argument("--trace", help="write one JSON line per millisecond here")
    given = parser.parse_args(argv)
    try:
        robot = read_robot(given.robot, dict(given.assume))
        wiring = read_wiring(given.netlist, robot.motors)
        pushes = [Push(*pair) for pair in given.push]
        pushes += [Push(*pair, tilt_only=True) for pair in given.spin]
        identity = {
            "label": "simulated",
            "robot": robot.name,
            "mujoco": mujoco.__version__,
            "robot_sha256": _digest(given.robot),
            "netlist_sha256": _digest(given.netlist),
        }
        with (
            open(given.trace, "w", encoding="utf-8")
            if given.trace
            else contextlib.nullcontext() as trace
        ):

            def record(row: dict[str, Any]) -> None:
                if trace is not None:
                    trace.write(json.dumps(row) + "\n")

            if trace is not None:
                record({"type": "header", **identity, "units": ROW_UNITS})
            found = simulate(
                robot, wiring, given.elf, given.seconds, tilt=math.radians(given.tilt_deg),
                pushes=tuple(pushes), watch=tuple(given.watch), record=record,
            )  # fmt: skip
    except (RobotError, OSError) as error:
        print(f"robotsim: {error}", file=sys.stderr)
        return 2
    answer = {**identity, "measured": found, "assumed": robot.assumed, "not_shown": NOT_SHOWN}
    print(json.dumps(answer, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
