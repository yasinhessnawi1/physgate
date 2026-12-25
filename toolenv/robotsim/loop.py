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

It prints one JSON object: whether the simulated robot stood, fell, or neither can be said and
why; what was measured, each number with its unit; what was assumed; and what is not shown.
Everything in it is simulated: a result here advises a person and proves nothing of the built
robot. It imports nothing of the harness.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import mujoco

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from board import (  # noqa: E402 - the line above finds it
    ANSWER_S,
    AVRSIM,
    Board,
    BoardError,
    not_modelled,
)
from body import SIDES, FirmwareSays, Robot, read_robot  # noqa: E402
from faults import FAULTS, broken  # noqa: E402
from machine import Machine, PackError  # noqa: E402
from quantities import RobotError, digest, digests_under  # noqa: E402
from wiring import read_wiring  # noqa: E402

MAX_SECONDS = 600.0
#: The longest a robot leans still, is lifted, or is steadied by the hand that starts it, each.
MAX_LIFT_S = 60.0
#: How long at the end "at the end" is.
LAST_S = 1.0
#: A robot must have been free this long to be called standing, which is as long as its drift is
#: taken over: none is said to stand whose rolling away was not looked at.
FREE_S = 2.0
#: A robot leaning more than this in its last second is not called standing. Our own figure.
UPRIGHT_DEG = 10.0
STOOD, FELL, NOT_DECIDED = "stood", "fell", "not decided"
#: What the motors are at the end. A driver that is awake and drives nothing for a moment is not
#: switched off: a robot at rest needs no command.
ON, OFF, NO_COMMAND = "on", "off", "no command"
#: The shapes the inertial sensor's filter may have (avrsim's mpu6050.js), the first the usual.
FILTER_SHAPES = ("one pole", "two poles")
CLOCK_HZ = 16e6
#: Held level, a firmware may have nothing to command, so a driver it has kept awake this long
#: is let go too; not one tied awake, which says nothing of the firmware.
AWAKE_MS = 100
NEVER_LET_GO = (
    "the firmware never drove or held a motor, so the robot was held throughout and nothing of "
    "its motion was measured"
)
#: Why the motors went off in the hand, where something in the run says it; the first that does.
RESET, CHECK, SENSOR = (
    "the chip reset itself",
    "the firmware's own self-check failed",
    "the firmware gave up on its inertial sensor",
)
#: What no run shows, each with a few words for it.
NOT_SHOWN = {
    "supply dips": "the chip's 5 V stays exact, so a chip that resets because the motors pull the "
    "supply down (a brown-out) is not seen",
    "missed encoder counts": "every edge of an encoder reaches the chip clean: counts lost to "
    "noise, bounce or a weak signal are not seen",
    "a real hand": "the simulated hand holds the robot at a tilt and slows its rolling, does not "
    "keep it from turning on the spot unless a line says so, and opens only while the motors run: "
    "a real hand does all of that differently",
    "friction that sticks": "the simulated friction only slows a wheel: a real gearbox holds still "
    "until it is pushed hard enough, and a balancing robot then rocks a little all the time",
    "rolling at a crawl": "the simulated rolling resistance fades to almost nothing as a wheel "
    "gets slow, and a real floor's does not: a slow roll's speed, and how far it gets in a "
    "minute, are the simulation's figures and not the robot's",
    "ways of assembly": "which way a motor turns on red positive, which encoder channel leads and "
    "how the inertial sensor is mounted, where the design does not say: a run holds for the "
    "setting it names only, and a bench check settles it",
    "the robot as built": "whether it weighs what the parts list says, with its weight where the "
    "list puts it, beyond the numbers this report names as unmeasured: weigh it",
    "commands": "commands over USB and what needs one: driving, turning, stopping at an obstacle",
    "sensor noise": "the noise of the sensors, and vibration",
    "breakage": "whether the parts and pads survive a fall, and what they do as they give",
    "tyres past their grip": "how tyres slip and hop when they are driven past their grip: the "
    "simulated wheels then bounce, so what follows a hard shove or a hand on the robot is a rough "
    "picture",
    "floors": "uneven or soft floors, and the flex of the frame, tyres and gears",
    "the driver's current limit": "that the motor driver limits its current, and switches itself "
    "off when it gets hot",
    "heat": "the motors' inductance and heating",
    "a battery running down": "the pack's discharge: its voltage sags with current and does not "
    "fall with time",
    "the supply wiring": "the supply wiring, the switch and the fuse, which the netlist reader "
    "does not check",
}


@dataclass(frozen=True)
class Push:
    """A push ``at_s`` seconds after the robot is let go, sized by the tilt rate it gives.

    With ``tilt_only`` the tilt rate changes and the wheels' rate does not; otherwise it is a
    horizontal impulse at the body's centre of mass, which moves both.
    """

    at_s: float
    tilt_rate: float
    tilt_only: bool = False


@dataclass(frozen=True)
class Pack:
    """The pack's voltage with no load becomes ``voltage``, ``at_s`` after the robot is let go."""

    at_s: float
    voltage: float


@dataclass(frozen=True)
class Lay:
    """A hand that lays the robot down and lets it go again.

    It takes the robot ``at_s`` after it was let go the first time, turns it to ``tilt`` over
    ``over_s`` and holds it there for ``held_s``.
    """

    at_s: float
    tilt: float
    over_s: float
    held_s: float


@dataclass(frozen=True)
class Lift:
    """How a robot is started by hand: leant on its feet, still, then lifted upright and let go.

    From power-on it leans at ``rests_at`` on its own for ``still_s``. Then a hand turns it upright
    over ``over_s`` and steadies it there for ``held_s``. The motors may start in the hand, and it
    opens only while they run: nobody lets go of a robot that does nothing.
    """

    rests_at: float
    still_s: float
    over_s: float
    held_s: float
    #: How far off the upright the hand steadies it, forward positive.
    upright: float = 0.0
    #: Whether it also keeps the robot from turning on the spot, which it leaves free otherwise.
    against_turning: bool = False

    def __post_init__(self) -> None:
        """Refuse a hand that takes no time to lift, or longer than a person would."""
        for what, lasts in (("leaning still", self.still_s), ("lift", self.over_s),
                            ("steadying", self.held_s)):  # fmt: skip
            if not 0 <= lasts <= MAX_LIFT_S:
                raise RobotError(f"the {what} lasts {lasts} s, not 0 to {MAX_LIFT_S:g} s")
        if self.over_s == 0:
            raise RobotError("a robot is not lifted in no time at all")

    @property
    def lasts_s(self) -> float:
        """How long the hand needs at least."""
        return self.still_s + self.over_s + self.held_s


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


@dataclass
class Hand:
    """What the motors did before the robot was let go; the steps count from power-on."""

    acted: int | None = None
    leant: float = 0.0
    running: bool = False
    stops: list[dict[str, Any]] = field(default_factory=list)
    fastest: float = 0.0
    turned: float = 0.0
    faced: float = 0.0
    began_at: tuple[float, float] = (0.0, 0.0)
    moved: float = 0.0

    def see(self, step: int, acts: bool, off: bool, machine: Machine) -> bool:
        """Take one millisecond in the hand; whether the motors went off in it."""
        if self.acted is None:
            if not acts:
                return False
            self.acted, self.running = step, True
            self.faced, self.began_at = machine.heading(), machine.place()
            self.leant = machine.tilt()
        faces = machine.heading()
        self.turned += math.remainder(faces - self.faced, 2 * math.pi)
        self.faced = faces
        self.moved = max(self.moved, math.dist(machine.place(), self.began_at))
        rates = (abs(float(machine.data.qvel[at])) for at in machine.shaft_rate)
        self.fastest = max(self.fastest, *rates)
        stopped = self.running and off
        self.running = not off if self.running else acts
        return stopped

    def told(self, whole: bool) -> dict[str, Any]:
        """As the answer has it; ``whole`` is whether all of the time in the hand was simulated."""
        ran = self.acted is not None
        return {
            "motors_first_acted_after_power_on": (
                None if self.acted is None else _seconds(self.acted / 1000)
            ),
            "leant_then": {"value": math.degrees(self.leant), "unit": "deg"} if ran else None,
            "motors_stopped": self.stops,
            # The furthest and the fastest since the motors first acted.
            "fastest_wheel": (
                {"value": self.fastest / (2 * math.pi), "unit": "turns/s"} if ran else None
            ),
            "turned": {"value": math.degrees(self.turned), "unit": "deg"} if ran else None,
            "moved": {"value": self.moved, "unit": "m"} if ran else None,
            "whole": whole,
        }


@dataclass
class Seen:
    """What a run showed, gathered as it goes; the steps count from power-on."""

    steps: int
    done: int = 0
    released: int | None = None
    #: How long the motors have been switched off, and how long they were given no command.
    off_ms: int = 0
    quiet: int = 0
    fell: tuple[int, list[str]] | None = None
    resets: int = 0
    check_ready: bool = True
    check_failed: int | None = None
    ended: str | None = None
    #: Whether the caller asked for the run to end where it did, a while after a fall.
    stopped: bool = False
    last: list[float] = field(default_factory=list)
    laid: int | None = None
    held_down: bool = False
    hand_from: float = 0.0
    turned: float = 0.0
    faced: float = 0.0
    #: How it leant when a hand took it to lift it.
    lifted_from: float | None = None
    #: Where on the floor it was let go.
    origin: tuple[float, float] = (0.0, 0.0)
    says_on: bool | None = None
    hand: Hand = field(default_factory=lambda: Hand())
    #: When a motor was first driven or held, in the hand or after it.
    acted: int | None = None
    #: What the firmware used that the simulated board does not model; None until it has said.
    unmodelled: list[str] | None = None

    def motors(self) -> str:
        """What the motors are now: ``ON``, ``OFF`` or ``NO_COMMAND``."""
        if self.off_ms:
            return OFF
        return ON if self.quiet < AWAKE_MS or self.says_on else NO_COMMAND


def spoiled(seen: Seen) -> list[str]:
    """What leaves a run unfit to say that anything is as it should be.

    A run that was not simulated to its end, or in which the chip reset itself or its firmware
    found a fault in itself, shows a robot that is not fine, whatever else it shows.
    """
    found = []
    if seen.ended is not None or seen.done < seen.steps and not seen.stopped:
        found.append(
            f"cut short at {seen.done / 1000:.3f} s of {seen.steps / 1000:.3f} s: "
            f"{seen.ended or 'the run stopped'}"
        )
    if seen.resets:
        found.append("the chip reset itself during the run")
    if seen.check_failed is not None:
        found.append(
            f"the firmware's own self-check failed {seen.check_failed / 1000:.3f} s after power-on"
        )
    if not seen.check_ready:
        found.append("the firmware's own self-check never read as passed")
    if seen.unmodelled is None:
        found.append(
            "the simulated board gave no account of the run, so it is not known whether the "
            "firmware used something it does not model"
        )
    elif seen.unmodelled:
        found.append(
            "the firmware used what the simulated board does not model "
            f"({', '.join(seen.unmodelled)}), so the run does not show what the real one does"
        )
    return found


def outcome(seen: Seen) -> dict[str, str]:
    """Whether the robot stood, fell, or neither can be said, and why.

    A fall that was seen is a fall whatever came after it, but not where the firmware used what
    the board does not model: there neither a fall nor standing is the firmware's own. A board
    that gave no account cut the run short, and a fall before that is still a fall; what is not
    known of it is told (:func:`spoiled`), and such a fall proves no cause. Standing
    is said only of a run that was simulated whole, with nothing in it that would have stopped
    the built robot; everything else is not decided, and none of it reads as standing.
    """

    def undecided(why: str) -> dict[str, str]:
        return {"value": NOT_DECIDED, "reason": why}

    wrong = spoiled(seen)
    if seen.released is not None and seen.fell is not None:
        at = (seen.fell[0] - seen.released) / 1000
        fell = (
            f"its body touched the floor {at:.3f} s after it was let go ({', '.join(seen.fell[1])})"
        )
        if seen.unmodelled:
            return undecided("; ".join([*wrong, fell]))
        return {"value": FELL, "reason": fell}
    if seen.released is None and seen.ended is None and seen.done == seen.steps:
        return undecided("; ".join([_never_let_go(seen.hand), *wrong]))
    if wrong:
        return undecided("; ".join(wrong))
    if seen.laid is not None:
        return undecided("it was laid down by hand, so whether it stands was not asked")
    motors = seen.motors()
    if motors == OFF:
        return undecided("its motors were switched off at the end")
    assert seen.released is not None
    if seen.done - seen.released < FREE_S * 1000:
        return undecided(f"it was free for less than {FREE_S:g} s")
    leaning = math.degrees(max(map(abs, seen.last)))
    if leaning > UPRIGHT_DEG:
        return undecided(f"it leant {leaning:.1f} deg in its last second and had not fallen yet")
    return {
        "value": STOOD,
        "reason": f"simulated whole, {(seen.done - seen.released) / 1000:.3f} s free, its body "
        "never on the floor and "
        + ("its motors on" if motors == ON else "its motors given no command")
        + " at the end",
    }


def _never_let_go(hand: Hand) -> str:
    """Why a robot simulated whole was held to the end: its motors never ran, or did and stopped."""
    if hand.acted is None:
        return NEVER_LET_GO
    return (
        f"its motors ran in the hand from {hand.acted / 1000:.3f} s after power-on and were off "
        "when the hand was to let go, so it was held throughout"
    )


def _within(what: str, at_s: float, let_go: float, seconds: float) -> None:
    """Refuse what the run would end without doing."""
    if let_go + at_s >= seconds:
        raise RobotError(
            f"the {what} {at_s:g} s after it is let go falls after the end: the run lasts "
            f"{seconds:g} s" + (f" and it was let go at {let_go:g} s" if let_go else "")
        )


def simulate(
    robot: Robot,
    wiring: dict[str, Any],
    elf: str,
    seconds: float,
    *,
    tilt: float = 0.0,
    pushes: tuple[Push, ...] = (),
    pack: tuple[Pack, ...] = (),
    lay: Lay | None = None,
    lift: Lift | None = None,
    faults: tuple[str, ...] = (),
    filter_shape: str = FILTER_SHAPES[0],
    hand: float = 1.0,
    stop_after_fall: float | None = None,
    stop_only_before: float = math.inf,
    watch: tuple[tuple[str, str], ...] = (),
    record: Callable[[dict[str, Any]], None] = lambda row: None,
    avrsim: str = AVRSIM,
    answer_s: float = ANSWER_S,
) -> dict[str, Any]:
    """Run the robot with its firmware for ``seconds`` of board time from power-on.

    Args:
        robot: The robot (:func:`body.read_robot`).
        wiring: Its wiring (:func:`wiring.read_wiring`).
        elf: The compiled firmware.
        seconds: How long, the firmware's start included; a lift's time comes on top.
        tilt: The tilt it is held at until it is let go, in radians.
        pushes: The pushes it gets after that.
        pack: What the pack's voltage becomes after that.
        lay: How a hand lays it down after that, if one does.
        lift: How a hand starts it; None holds it still at ``tilt`` until its motors start.
        faults: What is broken on purpose (:data:`faults.FAULTS`).
        filter_shape: The shape of the sensor's filter (:data:`FILTER_SHAPES`).
        hand: How firm the hand is that lifts it or lays it down, against :data:`machine.HAND`.
        stop_after_fall: End the run this long after a fall; None runs it to its end.
        stop_only_before: Only after a fall this early (s after it is let go).
        watch: Variables of the firmware to record: (symbol, type).
        record: Called with each millisecond's row.
        avrsim: The simulator's launcher.
        answer_s: How long the simulator may take over one answer.

    Returns:
        The measurements, each with its unit.
    """
    asked_s = seconds
    seconds += lift.lasts_s if lift is not None else 0
    if not asked_s > 0 or not seconds <= MAX_SECONDS:
        raise RobotError(f"a run lasts more than 0 and at most {MAX_SECONDS} s, its lift included")
    planned = [("push", push.at_s) for push in pushes]
    planned += [("change of the pack", change.at_s) for change in pack]
    if lay is not None:
        planned.append(("hand's letting go", lay.at_s + lay.over_s + lay.held_s))
    for what, at_s in planned:
        _within(what, at_s, 0, asked_s)
    it = broken(robot, wiring, faults)
    robot, wiring = it.robot, it.wiring
    says = robot.firmware
    check = says.self_check
    watched = list(
        dict.fromkeys(
            [
                *watch,
                *([check] if check else []),
                *([says.motors_on] if says.motors_on else []),
                *([says.sensor_ready] if says.sensor_ready else []),
                *((symbol, kind) for symbol, kind, _ in (says.counts or {}).values()),
            ]
        )
    )
    setup, steady = board_setup(robot, wiring, [{"symbol": s, "type": t} for s, t in watched])
    setup["imu"] = {**setup["imu"], "filter": filter_shape}
    machine = Machine(robot, tilt if lift is None else lift.rests_at, it.strength, hand)
    if lift is not None:
        machine.against_turning = lift.against_turning
    standby_wired = setup["driver"]["stby"] not in ("high", "low")
    waiting = sorted(pushes, key=lambda push: push.at_s)
    fading = sorted(pack, key=lambda change: change.at_s)
    seen = Seen(steps=round(seconds * 1000), check_ready=check is None)
    awake_ms = 0
    asleep_again: int | None = None
    peak = 0.0
    most_current, least_pack = 0.0, robot.battery.voltage
    driven = dict.fromkeys(SIDES, 0.0)
    board: Board | None = None
    end: dict[str, Any] | None = None
    started = time.perf_counter()
    try:
        board = Board(elf, setup, avrsim, answer_s)
        for step in range(seen.steps):
            released = seen.released
            if released is not None:
                while waiting and step >= released + round(waiting[0].at_s * 1000):
                    push = waiting.pop(0)
                    (machine.spin_body if push.tilt_only else machine.push)(push.tilt_rate)
                while fading and step >= released + round(fading[0].at_s * 1000):
                    machine.set_pack(fading.pop(0).voltage)
                if lay is not None:
                    _hand(machine, lay, (step - released) / 1000, seen, step)
            if released is None and lift is not None:
                _lifted(machine, lift, step / 1000, tilt + lift.upright, seen)
            in_place = released is None and lift is None
            felt = machine.imu_held() if in_place else machine.imu()
            accel, gyro = it.sensed(*felt)
            volts = dict(steady)
            if "pack" in setup["analog"]:
                volts["pack"] = min(5.5, machine.pack_voltage * wiring["pack_share"])
            answer = board.step(
                {
                    "accel_g": accel,
                    "gyro_dps": gyro,
                    "counts": it.counted(machine.counts()),
                    "analog_v": volts,
                }
            )
            shares = [answer["driver"][channel] for channel in ("a", "b")]
            awake = any(s["standby"] < 1 for s in shares)
            awake_ms = awake_ms + 1 if awake and standby_wired else 0
            acts = any(s["standby"] + s["off"] < 1 for s in shares)
            seen.resets = answer["resets"]
            if check and seen.check_failed is None:
                # Until the firmware has cleared its memory the variable holds what was there.
                failed = answer["watch"][check[0]] != 0
                if failed and seen.check_ready:
                    seen.check_failed = step
                seen.check_ready |= not failed
            started_up = acts or awake_ms >= AWAKE_MS
            ready = lift is None or step >= round(lift.lasts_s * 1000)
            if released is None and started_up and ready:
                seen.released = released = step
                machine.hold(None)
                seen.origin = machine.place()
                seen.faced = machine.heading()
                for what, at_s in planned:
                    _within(what, at_s, step / 1000, seconds)
            if says.motors_on:
                seen.says_on = answer["watch"][says.motors_on[0]] != 0
            if acts and seen.acted is None:
                seen.acted = step
            # Off is the driver put to sleep, or the firmware's own word with nothing driven.
            off = not awake or (seen.says_on is False and not acts)
            if released in (None, step) and seen.hand.see(step, acts, off, machine):
                seen.hand.stops.append(
                    {
                        "after_power_on": _seconds(step / 1000),
                        **_stopped(says, answer, seen, machine, accel),
                    }
                )
            if released is not None or lift is not None:
                driven, closed = driven_and_closed(answer["driver"], wiring)
                machine.advance(driven, closed)
                broke = machine.unstable()
                if broke is not None:
                    # MuJoCo may have put the robot back to where it began: this is no motion.
                    seen.ended = f"the physics broke down: {broke}"
                    break
            if released is not None:
                seen.quiet = 0 if acts else seen.quiet + 1
                seen.off_ms = seen.off_ms + 1 if off else 0
                tilted = machine.tilt()
                peak = max(peak, abs(tilted))
                faces = machine.heading()
                seen.turned += math.remainder(faces - seen.faced, 2 * math.pi)
                seen.faced = faces
                seen.last.append(tilted)
                if len(seen.last) > LAST_S * 1000:
                    seen.last.pop(0)
                if not awake and asleep_again is None:
                    asleep_again = step
                touching = machine.touching()
                if touching and seen.fell is None and seen.laid is None:
                    seen.fell = (step, touching)
                if touching and machine.in_hand:
                    seen.held_down = True
                most_current = max(most_current, *map(abs, machine.current))
                least_pack = min(least_pack, machine.pack_voltage)
            seen.done = step + 1
            record(_row(step, seen, machine, answer, driven, (felt, (accel, gyro))))
            if answer["evidence_end"] is not None:
                seen.ended = (
                    "the simulated board can stand behind nothing after it: "
                    f"{answer['evidence_end'].get('cause')}"
                )
                break
            if (
                stop_after_fall is not None
                and seen.fell is not None
                and released is not None
                and seen.fell[0] < released + stop_only_before * 1000
                and step >= seen.fell[0] + round(stop_after_fall * 1000)
            ):
                seen.stopped = True
                break
        end = board.finish()
        seen.unmodelled = not_modelled(end)
    except BoardError as error:
        seen.ended = seen.ended or str(error)
    except PackError as error:
        seen.ended = str(error)
    finally:
        if board is not None:
            board.close()
    wall = time.perf_counter() - started
    let_go = seen.released is not None

    def since(step: int | None) -> dict[str, Any] | None:
        if step is None or seen.released is None:
            return None
        return {"value": (step - seen.released) / 1000, "unit": "s"}

    return {
        "asked": {
            "seconds": _seconds(asked_s),
            "lifted": None
            if lift is None
            else {
                "rests_at": {"value": math.degrees(lift.rests_at), "unit": "deg"},
                "still": _seconds(lift.still_s),
                "over": _seconds(lift.over_s),
                "held": _seconds(lift.held_s),
                "held_at": {"value": math.degrees(tilt + lift.upright), "unit": "deg"},
                "against_turning": lift.against_turning,
            },
            "tilt": {"value": math.degrees(tilt), "unit": "deg"},
            "pushes": [
                {
                    "after_let_go": _seconds(push.at_s),
                    "tilt_rate": {"value": push.tilt_rate, "unit": "rad/s"},
                    "moves": "the tilt alone" if push.tilt_only else "the whole robot",
                    "given": push not in waiting,
                }
                for push in pushes
            ],
            "pack": [
                {
                    "after_let_go": _seconds(change.at_s),
                    "voltage": {"value": change.voltage, "unit": "V"},
                    "given": change not in fading,
                }
                for change in pack
            ],
            "laid_down": None
            if lay is None
            else {
                "after_let_go": _seconds(lay.at_s),
                "tilt": {"value": math.degrees(lay.tilt), "unit": "deg"},
                "over": _seconds(lay.over_s),
                "held": _seconds(lay.held_s),
                "given": seen.laid is not None,
                "on_the_floor_in_the_hand": seen.held_down,
            },
            "broken_on_purpose": list(faults),
            "modelled": {"filter_shape": filter_shape, "hand": {"value": hand, "unit": "1"}},
            "stopped_after_a_fall": None if stop_after_fall is None else _seconds(stop_after_fall),
        },
        "outcome": outcome(seen),
        "spoiled_by": spoiled(seen),
        # None where the board gave no account of the run.
        "firmware_used_unmodelled": seen.unmodelled,
        "chip_resets": [
            {
                "cause": reset.get("cause"),
                "after_power_on": _seconds(reset.get("cycle", 0) / CLOCK_HZ),
            }
            for reset in end["resets"][1:]
        ]
        if end
        else None,
        "firmware_self_check": {
            "watched": check[0] if check else None,
            "first_failed_after_power_on": (
                None if seen.check_failed is None else _seconds(seen.check_failed / 1000)
            ),
        },
        "let_go_after_power_on": (
            None if seen.released is None else _seconds(seen.released / 1000)
        ),
        # Over the whole run: a driver may be awake for a while before it is first given a command.
        "motors_first_acted_after_power_on": (
            None if seen.acted is None else _seconds(seen.acted / 1000)
        ),
        "simulated_whole": seen.ended is None and (seen.done == seen.steps or seen.stopped),
        "in_the_hand": seen.hand.told(let_go or seen.ended is None and seen.done == seen.steps),
        "largest_tilt": {"value": math.degrees(peak), "unit": "deg"} if let_go else None,
        "tilt_in_the_last_second": (
            None
            if len(seen.last) < LAST_S * 1000 or seen.done < seen.steps
            else {
                "value": [math.degrees(min(seen.last)), math.degrees(max(seen.last))],
                "unit": "deg",
            }
        ),
        "body_first_touched_the_floor": (
            None if seen.fell is None else {**(since(seen.fell[0]) or {}), "shapes": seen.fell[1]}
        ),
        "driver_first_put_to_sleep": since(asleep_again),
        "motors_at_the_end": seen.motors() if let_go else None,
        "motors_last_went_off": (
            since(seen.done - seen.off_ms) if let_go and seen.motors() == OFF else None
        ),
        "travelled": {"value": math.dist(machine.place(), seen.origin), "unit": "m"}
        if let_go
        else None,
        "turned": {"value": math.degrees(seen.turned), "unit": "deg"} if let_go else None,
        "largest_motor_current": {"value": most_current, "unit": "A"} if let_go else None,
        "least_pack_voltage": {"value": least_pack, "unit": "V"} if let_go else None,
        "simulated_time": _seconds(seen.done / 1000),
        "wall_time": _seconds(wall),
        "board": {**(board.header if board else {}), "end": end},
    }


def _stopped(
    says: FirmwareSays, answer: dict[str, Any], seen: Seen, machine: Machine, accel: list[float]
) -> dict[str, Any]:
    """Why the motors went off just now, as far as the run says it, and how the robot leant then.

    A firmware is not asked for a reason it does not keep: where nothing says why, ``why`` is
    None, and the lean beside it is a fact and no cause.
    """
    why = None
    if answer["resets"]:
        why = RESET
    elif seen.check_failed is not None:
        why = CHECK
    elif says.sensor_ready and answer["watch"][says.sensor_ready[0]] == 0:
        why = SENSOR
    taken = machine.robot.imu_mounted if says.mounting is None else says.mounting
    ahead, up = (sum(a * f for a, f in zip(accel, taken[:, at], strict=True)) for at in (0, 2))
    return {
        "why": why,
        "leant": {"value": math.degrees(machine.tilt()), "unit": "deg"},
        "leant_by_its_sensor": {"value": math.degrees(math.atan2(-ahead, up)), "unit": "deg"},
        "turned": {"value": math.degrees(seen.hand.turned), "unit": "deg"},
        "pack": {"value": machine.pack_voltage, "unit": "V"},
    }


def _hand(machine: Machine, lay: Lay, since_let_go: float, seen: Seen, step: int) -> None:
    """Move the hand that lays the robot down on by a millisecond."""
    into = since_let_go - lay.at_s
    if into < 0:
        return
    if seen.laid is None:
        seen.laid = step
        seen.hand_from = machine.tilt()
    if into >= lay.over_s + lay.held_s:
        machine.hold(None)
        return
    machine.hold(*_eased(seen.hand_from, lay.tilt, into / lay.over_s, lay.over_s))


def _eased(start: float, end: float, share: float, over_s: float) -> tuple[float, float]:
    """The tilt and the rate of a hand ``share`` of the way through a turn that takes ``over_s``.

    Eased in and out: a hand that starts and stops at once jolts the sensor out of its range.
    """
    way, done = end - start, math.pi * min(1.0, max(0.0, share))
    tilt = start + way * (1 - math.cos(done)) / 2
    return tilt, way * math.sin(done) * math.pi / (2 * over_s)


def _lifted(
    machine: Machine, lift: Lift, since_power_on: float, upright: float, seen: Seen
) -> None:
    """Move the hand that starts the robot on by a millisecond, once it has taken hold."""
    if since_power_on < lift.still_s:
        return
    if seen.lifted_from is None:
        seen.lifted_from = machine.tilt()
    share = (since_power_on - lift.still_s) / lift.over_s
    machine.hold(*_eased(seen.lifted_from, upright, share, lift.over_s))


def _seconds(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "s"}


#: The unit of each number in a trace row; the header line carries it.
ROW_UNITS = {
    "t": "s", "tilt": "deg", "tilt_rate": "deg/s", "x": "m", "y": "m", "heading": "deg",
    "shaft_rate": "rad/s", "current": "A", "pack": "V", "drawn": "A", "floor_force": "N",
    "counts": "1", "rolled": "1", "applied": "1", "driver": "1", "imu_reads": "1",
    "turned": "deg", "asked_current": "A", "accel_g": "9.80665 m/s**2", "gyro_dps": "deg/s",
}  # fmt: skip


def _row(
    step: int,
    seen: Seen,
    machine: Machine,
    answer: dict[str, Any],
    driven: dict[str, float],
    sensor: tuple[Any, Any],
) -> dict[str, Any]:
    (accel, gyro), (accel_given, gyro_given) = sensor
    pull = [driven[side] for side in SIDES]
    red_positive = machine.current
    row = {
        "t": (step + 1) / 1000,
        "released": seen.released is not None,
        "laid": seen.laid is not None,
        "tilt": math.degrees(machine.tilt()),
        "tilt_rate": math.degrees(machine.tilt_rate()),
        # From where it was let go.
        "x": machine.place()[0] - seen.origin[0],
        "y": machine.place()[1] - seen.origin[1],
        "heading": math.degrees(machine.heading()),
        # Turned in all since it was let go; a heading starts again after half a turn.
        "turned": math.degrees(seen.turned),
        # What the sensor was in and what it gave, on its own axes.
        "accel_g": {"true": accel, "given": accel_given},
        "gyro_dps": {"true": gyro, "given": gyro_given},
        "shaft_rate": [float(machine.data.qvel[at]) for at in machine.shaft_rate],
        "current": [float(i) for i in machine.current],
        "asked_current": [float(i) for i in machine.asked_current],
        "pack": machine.pack_voltage,
        # What the motors take from the pack, and what the electronics do.
        "drawn": machine.robot.battery.logic_current
        + sum(float(d * i) for d, i in zip(pull, red_positive, strict=True)),
        "counts": machine.counts(),
        "rolled": machine.rolled(),
        # The share of the time each motor is driven, forward positive.
        "applied": {
            side: float(sign * d)
            for side, sign, d in zip(SIDES, machine.motor_sign, pull, strict=True)
        },
        "touching": machine.touching(),
        "floor_force": machine.floor_force(),
        "driver": answer["driver"],
        "resets": answer["resets"],
        "imu_reads": answer["imu_reads"],
    }
    if "watch" in answer:
        row["firmware_says"] = answer["watch"]
    return row


def digests(robot: Robot, description: str, netlist: str, elf: str) -> dict[str, Any]:
    """The bytes a run rests on: the robot's files, its drawing, its firmware, the simulation."""
    files = {os.path.basename(description): digest(description, "the description")}
    files |= {name: digest(path, name) for name, path in sorted(robot.files.items())}
    code = simulation_files()
    return {
        "robot_files": files,
        "robot_sha256": _together(files),
        "netlist_sha256": digest(netlist, "the netlist"),
        "elf_sha256": digest(elf, "the firmware"),
        "simulation_files": code,
        "simulation_sha256": _together(code),
    }


def simulation_files() -> dict[str, str]:
    """Every file of the simulation by its digest: this code, the simulated board, its library."""
    here = os.path.dirname(os.path.abspath(__file__))
    board = os.path.dirname(os.path.dirname(AVRSIM))
    own = [name for name in os.listdir(here) if name.endswith(".py")]
    found = {f"robotsim/{name}": digest(os.path.join(here, name), name) for name in own}
    # In a tool environment the board or its library may lie behind a link.
    under = digests_under(board, "the simulated board", links=True)
    return dict(sorted({**found, **{f"avrsim/{name}": sha for name, sha in under.items()}}.items()))


def _together(files: dict[str, str]) -> str:
    listed = "".join(f"{sha}  {name}\n" for name, sha in sorted(files.items()))
    return hashlib.sha256(listed.encode()).hexdigest()


def _hand_laid(text: str) -> Lay:
    at, tilt, over, held = (float(part) for part in text.split(","))
    if not all(map(math.isfinite, (at, tilt, over, held))) or at < 0 or over <= 0 or held < 0:
        raise ValueError(text)
    return Lay(at, math.radians(tilt), over, held)


def _pair(text: str) -> tuple[float, float]:
    at, rate = (float(part) for part in text.split(","))
    if not (math.isfinite(at) and math.isfinite(rate) and at >= 0):
        raise ValueError(text)
    return at, rate


def _setting(text: str) -> tuple[str, float | str]:
    name, value = text.split("=", 1)
    try:
        return name, float(value)
    except ValueError:
        return name, value


def _symbol(text: str) -> tuple[str, str]:
    symbol, kind = text.rsplit(":", 1)
    return symbol, kind


def main(argv: list[str]) -> int:
    """Run from the command line; 0 stood or fell, 3 not decided, 2 refused."""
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
        "--pack", type=_pair, action="append", default=[], metavar="AT_S,VOLTS",
        help="the pack's voltage with no load from then on",
    )  # fmt: skip
    parser.add_argument(
        "--lay", type=_hand_laid, metavar="AT_S,TILT_DEG,OVER_S,HELD_S",
        help="a hand lays the robot down at this tilt, holds it and lets it go",
    )  # fmt: skip
    parser.add_argument(
        "--fault", action="append", default=[], metavar="FAULT", choices=tuple(FAULTS),
        help="break one part on purpose: " + ", ".join(FAULTS).replace("%", "%%"),
    )  # fmt: skip
    parser.add_argument(
        "--filter-shape", default=FILTER_SHAPES[0], choices=FILTER_SHAPES,
        help="the shape of the inertial sensor's filter, which its maker does not give",
    )  # fmt: skip
    parser.add_argument("--stop-after-fall", type=float, metavar="S")
    parser.add_argument(
        "--assume", type=_setting, action="append", default=[], metavar="NAME=VALUE",
        help="an assumed number's other value, in its own unit and range, or another of an "
        "assumed way's options",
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
            **digests(robot, given.robot, given.netlist, given.elf),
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
                pack=tuple(Pack(*pair) for pair in given.pack), lay=given.lay,
                faults=tuple(given.fault), stop_after_fall=given.stop_after_fall,
                filter_shape=given.filter_shape,
            )  # fmt: skip
    except (RobotError, OSError) as error:
        print(f"robotsim: {error}", file=sys.stderr)
        return 2
    answer = {
        **identity,
        "measured": found,
        "assumed": robot.assumed,
        "not_shown": [*NOT_SHOWN.values()],
    }
    print(json.dumps(answer, indent=2))
    return 3 if found["outcome"]["value"] == NOT_DECIDED else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
