"""The robot's body in motion: MuJoCo stepped a millisecond at a time under its motors.

A motor is its winding's resistance, its torque constant and its back-EMF: the driver holds its
winding at the pack's voltage, the other way round, or shorted, for its share of the
millisecond, and the current is that share's average (the winding's inductance smooths it and
is not modelled). The pack sags by its own resistance times what it is asked for.

It imports nothing of the harness.
"""

from __future__ import annotations

import math
import os
import sys
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import mujoco
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import (  # noqa: E402 - the line above finds it
    COUNTERCLOCKWISE,
    GRAVITY,
    SIDES,
    STEP_S,
    SUBSTEPS,
    Robot,
    model_xml,
)
from quantities import RobotError  # noqa: E402

#: A push's force lasts this long: short beside the fall, long beside a step.
PUSH_S = 0.002
#: A hand on the robot: how stiffly it turns the body to the tilt it wants (N m/rad), how it
#: steadies the turning (N m s/rad), and how it keeps the robot in its place (N s/m). Stiff
#: beside the robot's own weight and motors, soft beside a millisecond. Our own figures.
HAND = (30.0, 0.5, 40.0)
#: How firmly a hand that also keeps the robot from turning on the spot does so (N m s/rad): the
#: wheels' whole grip on the floor then turns it by some fifteen degrees a second. Our own figure.
AGAINST_TURNING = 2.0


class PackError(Exception):
    """The pack cannot give what the motors and the electronics ask of it."""


def currents(
    robot: Robot,
    driven: Mapping[str, float],
    closed: Mapping[str, float],
    rates: Any,
    strength: Any = 1.0,
) -> tuple[Any, float]:
    """Each motor's average current and the pack's voltage under them.

    Args:
        robot: The robot.
        driven: By side, the share of the time the pack is across the motor, red positive, less
            the share it is across it the other way.
        closed: By side, the share of the time the winding is in a closed circuit at all.
        rates: Each output shaft's rate, red-positive's own direction positive, left first.
        strength: The share of its current each motor takes, 1 where it is as the design says.
    """
    motor, battery = robot.motor, robot.battery
    resistance = motor.resistance + motor.driver_resistance
    d = np.array([driven[side] for side in SIDES])
    c = np.array([closed[side] for side in SIDES])
    back = c * motor.back_emf_constant * np.asarray(rates)
    # The pack gives each motor its current for the share d of the time (it takes some back when
    # the motor drives it), so its voltage and the currents are solved together.
    open_voltage = battery.voltage - battery.resistance * (
        battery.logic_current - float(d @ (strength * back)) / resistance
    )
    voltage = open_voltage / (1 + battery.resistance * float(d @ (strength * d)) / resistance)
    if voltage <= 0:
        raise PackError("the pack's voltage falls to zero under its load")
    return strength * (d * voltage - back) / resistance, voltage


class Machine:
    """One robot on the floor, held at a tilt until it is let go."""

    def __init__(
        self, robot: Robot, tilt: float = 0.0, strength: Any = 1.0, hand: float = 1.0
    ) -> None:
        """Stand the robot on its wheels, tilted forward by ``tilt`` radians, at rest.

        ``strength`` is each motor's (:func:`currents`); ``hand`` scales ``HAND``.
        """
        self.robot = robot
        self.strength = strength * np.ones(2)
        self.hand = hand
        #: Whether the hand also keeps the robot from turning on the spot.
        self.against_turning = False
        try:
            self.model = mujoco.MjModel.from_xml_string(model_xml(robot))
        except ValueError as error:
            line = str(error).splitlines()[0][:300]
            raise RobotError(f"MuJoCo refuses the robot: {line}") from None
        self.data = mujoco.MjData(self.model)
        joints = [self.model.joint(f"{side} shaft") for side in SIDES]
        self.shaft_at = [int(j.qposadr[0]) for j in joints]
        self.shaft_rate = [int(j.dofadr[0]) for j in joints]
        self.body = self.model.body("body").id
        self.hulls = {self.model.geom(name).id: name for name, _ in robot.hulls}
        self.floor = self.model.geom("floor").id
        turns = robot.motor
        ccw = np.array([COUNTERCLOCKWISE[side] for side in SIDES])
        self.motor_sign = ccw * (1 if turns.red_positive_turns == "counterclockwise" else -1)
        self.count_sign = ccw * (1 if turns.a_leads_b_turning == "counterclockwise" else -1)
        self.pack_voltage = robot.battery.voltage
        self.current = np.zeros(2)
        #: What each motor would take if it were as the design says.
        self.asked_current = np.zeros(2)
        self._force: tuple[float, float] | None = None
        self._hand: tuple[float, float] | None = None
        self.stand(tilt)

    def stand(self, tilt: float) -> None:
        """Put the robot upright on the floor at ``tilt``, at rest, its shafts at zero."""
        data = self.data
        mujoco.mj_resetData(self.model, data)
        data.qpos[2] = self.robot.wheel_radius - self._sinkage()
        data.qpos[3:7] = [math.cos(tilt / 2), 0, math.sin(tilt / 2), 0]
        self.settled()

    def settled(self) -> None:
        """Take the state as it is now as the start: a rate set from outside is no push."""
        mujoco.mj_forward(self.model, self.data)
        self._rates = self.data.qvel.copy()

    def _sinkage(self) -> float:
        """How far the upright robot's weight presses its wheels into the floor's softness.

        Let go at the exact height, it would fall that far first and its sensor read a jolt.
        """
        data = self.data
        low, high = 0.0, 0.1 * self.robot.wheel_radius
        for _ in range(40):
            middle = (low + high) / 2
            data.qpos[2] = self.robot.wheel_radius - middle
            mujoco.mj_forward(self.model, data)
            if data.qacc[2] < 0:
                low = middle
            else:
                high = middle
        return high

    # ---- what the sensors are given -----------------------------------------------------------

    def imu(self) -> tuple[list[float], list[float]]:
        """The specific force in g and the rate in deg/s, on the inertial sensor's own axes."""
        robot = self.robot
        accel = self.data.sensor("accel").data + robot.imu_accel_zero
        gyro = self.data.sensor("gyro").data + robot.imu_gyro_zero
        return (accel / GRAVITY).tolist(), np.degrees(gyro).tolist()

    def imu_held(self) -> tuple[list[float], list[float]]:
        """The same for a robot held still in a hand: gravity alone."""
        robot = self.robot
        frame = self.data.site("imu").xmat.reshape(3, 3)
        accel = frame.T @ np.array([0, 0, GRAVITY]) + robot.imu_accel_zero
        return (accel / GRAVITY).tolist(), np.degrees(robot.imu_gyro_zero).tolist()

    def counts(self) -> dict[str, int]:
        """Each encoder's count, up while its channel A leads."""
        per_radian = self.robot.motor.counts_per_turn / (2 * math.pi)
        return {
            side: math.floor(sign * float(self.data.qpos[at]) * per_radian)
            for side, sign, at in zip(SIDES, self.count_sign, self.shaft_at, strict=True)
        }

    # ---- what the robot does ------------------------------------------------------------------

    def tilt(self) -> float:
        """The body's tilt from upright about its own axle, forward positive, in radians.

        Taken on the body's own axes and not on the room's: a robot that has turned round leans
        forward where it faces, and a hand that took the room's front for its own would then
        push it over.
        """
        up = self.data.xmat[self.body].reshape(3, 3)[2]
        return math.atan2(-up[0], up[2])

    def tilt_rate(self) -> float:
        """The body's rate about its own y axis."""
        return float(self.data.qvel[4])

    def heading(self) -> float:
        """Which way the robot faces from above, left positive, in radians.

        By its axle, which points the same way however far the robot leans; its front does not.
        """
        axle = self.data.xmat[self.body].reshape(3, 3)[:, 1]
        return math.atan2(-axle[0], axle[1])

    def place(self) -> tuple[float, float]:
        """Where on the floor it is."""
        return float(self.data.qpos[0]), float(self.data.qpos[1])

    def unstable(self) -> str | None:
        """What MuJoCo warned of, if it did: it may have reset the robot to its start."""
        for kind, warning in enumerate(self.data.warning):
            if warning.number:
                return str(mujoco.mjtWarning(kind).name).removeprefix("mjWARN_").lower()
        return None

    def energy(self) -> float:
        """Kinetic and potential energy together, in joules."""
        rotors = self.robot.rotor_cross * self.tilt_rate() * self.data.qvel[self.shaft_rate].sum()
        return float(self.data.energy[0] + self.data.energy[1] + rotors)

    def touching(self) -> list[str]:
        """The body's shapes that touch the floor."""
        found = set()
        for contact in self.data.contact[: self.data.ncon]:
            pair = {int(contact.geom1), int(contact.geom2)}
            if self.floor in pair and contact.dist <= 0:
                found |= {self.hulls[g] for g in pair if g in self.hulls}
        return sorted(found)

    def floor_force(self) -> float:
        """The floor's upward force on the body's own shapes, in newtons."""
        total = 0.0
        force = np.zeros(6)
        for at, contact in enumerate(self.data.contact[: self.data.ncon]):
            pair = {int(contact.geom1), int(contact.geom2)}
            if self.floor in pair and pair & set(self.hulls):
                mujoco.mj_contactForce(self.model, self.data, at, force)
                total += float(force[0])
        return total

    def rolled(self) -> dict[str, float]:
        """How far each shaft has turned forward in the body, in encoder counts."""
        per_radian = self.robot.motor.counts_per_turn / (2 * math.pi)
        return {
            side: float(self.data.qpos[at]) * per_radian
            for side, at in zip(SIDES, self.shaft_at, strict=True)
        }

    # ---- moving it ----------------------------------------------------------------------------

    def push(self, tilt_rate: float) -> None:
        """Push the body forward at its centre of mass, over the next ``PUSH_S`` seconds.

        The push is the horizontal impulse that would change the tilt rate of the upright robot,
        rolling without slip, by ``tilt_rate`` in rad/s. The wheels are left to answer it.
        """
        matrix, height = self.robot.pendulum()
        per_newton_second = np.linalg.solve(matrix, [self.robot.wheel_radius, height])[1]
        self._force = (tilt_rate / per_newton_second / PUSH_S, self.data.time + PUSH_S)

    def spin_body(self, tilt_rate: float) -> None:
        """Change the body's tilt rate alone; the wheels keep their rate over the ground."""
        self.data.qvel[4] += tilt_rate
        for at in self.shaft_rate:
            self.data.qvel[at] -= tilt_rate
        self.settled()

    def _rotors(self) -> None:
        """Add what the rotors do to the body, and the body to them, to the applied forces.

        By the product term of a rotor's energy, ``c w_y q`` (:attr:`body.Robot.rotor_cross`),
        Lagrange's equations have ``c`` times the body's angular acceleration about its y axis
        act back on each shaft, and ``c`` times each shaft's on the body. Off that axis the
        same spin makes the rotors a gyroscope: their angular momentum ``h = c sum(q)`` along
        the body's y turns with the body, which takes the moment ``w x h``. The accelerations
        are the last half millisecond's, taken from the rates, so what one side gains the other
        has lost when the motion ends; the term is a few hundredths of the masses it acts
        between, so the half step's delay does not feed on itself.
        """
        data, cross = self.data, self.robot.rotor_cross
        gained = (data.qvel - self._rates) / STEP_S
        self._rates = data.qvel.copy()
        data.qfrc_applied[self.shaft_rate] -= cross * gained[4]
        spin = np.array([0, cross * float(data.qvel[self.shaft_rate].sum()), 0])
        reaction = np.cross(data.qvel[3:6], spin)
        reaction[1] += cross * float(gained[self.shaft_rate].sum())
        data.qfrc_applied[3:6] = -reaction

    def hold(self, tilt: float | None, rate: float = 0.0) -> None:
        """Take the body in a hand that turns it to ``tilt`` at ``rate``; None lets it go."""
        self._hand = None if tilt is None else (tilt, rate)

    @property
    def in_hand(self) -> bool:
        """Whether a hand holds the body."""
        return self._hand is not None

    def set_pack(self, voltage: float) -> None:
        """Give the pack another voltage with no load, as one that has run down."""
        self.robot = replace(self.robot, battery=replace(self.robot.battery, voltage=voltage))

    def _held(self) -> None:
        """Add what the hand does to the body to the applied forces."""
        assert self._hand is not None
        data, (stiffness, steadying, staying) = self.data, (self.hand * h for h in HAND)
        moment = stiffness * (self._hand[0] - self.tilt())
        moment -= steadying * (self.tilt_rate() - self._hand[1])
        across = data.xmat[self.body].reshape(3, 3)[:, 1]
        data.xfrc_applied[self.body, 3:6] += moment * across
        data.xfrc_applied[self.body, 0:2] -= staying * data.qvel[0:2]
        if self.against_turning:
            # The body's rate about the room's upright, from its rates about its own axes.
            about = float(data.xmat[self.body].reshape(3, 3)[2] @ data.qvel[3:6])
            data.xfrc_applied[self.body, 5] -= AGAINST_TURNING * about

    def _healthy(self, driven: Mapping[str, float], closed: Mapping[str, float], rates: Any) -> Any:
        """Each motor's current as the design has it, at the pack's voltage as it is."""
        motor = self.robot.motor
        pushed = np.array([driven[side] for side in SIDES]) * self.pack_voltage
        shorted = np.array([closed[side] for side in SIDES])
        back = shorted * motor.back_emf_constant * np.asarray(rates)
        return (pushed - back) / (motor.resistance + motor.driver_resistance)

    def advance(self, driven: Mapping[str, float], closed: Mapping[str, float]) -> None:
        """Move on by one millisecond with the motors driven so (:func:`currents`)."""
        model, data = self.model, self.data
        for _ in range(SUBSTEPS):
            rates = self.motor_sign * data.qvel[self.shaft_rate]
            self.current, self.pack_voltage = currents(
                self.robot, driven, closed, rates, self.strength
            )
            self.asked_current = self._healthy(driven, closed, rates)
            data.qfrc_applied[self.shaft_rate] = (
                self.motor_sign * self.robot.motor.torque_constant * self.current
            )
            self._rotors()
            data.xfrc_applied[self.body] = 0
            if self._force is not None:
                if data.time < self._force[1] - STEP_S / 2:
                    facing = self.heading()
                    data.xfrc_applied[self.body, 0] = self._force[0] * math.cos(facing)
                    data.xfrc_applied[self.body, 1] = self._force[0] * math.sin(facing)
                else:
                    self._force = None
            if self._hand is not None:
                self._held()
            mujoco.mj_step(model, data)
        mujoco.mj_forward(model, data)
