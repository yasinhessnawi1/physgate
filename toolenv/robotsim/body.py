"""A two-wheeled balancing robot as MuJoCo sees it, built from its design's description.

Axes: x forward, y left, z up, the origin midway between the wheels on their axis. The
masses and places come from the design's parts list; a part's own inertia comes from the
description (a tensor, or a box or cylinder of its size), and a part with none is a point. The
meshes are drawn only: what touches the floor is a cylinder for each wheel and the convex hull
of a few stated corners for everything else.

Each wheel hangs on its gearbox's output shaft, whose joint carries the motor's rotor as seen
through the gear, its friction and its torque; the encoder counts that shaft. Gear play is a
second joint between shaft and wheel, free inside its range.

The joint alone would let a rotor spin with its shaft and not with the body it is mounted in;
the rest of its motion is added in :meth:`machine.Machine.advance`.

Not in the model: the flex of the frame, the tyre and the gears.

It imports nothing of the harness, and MuJoCo only where a model is compiled.
"""

from __future__ import annotations

import csv
import io
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import quoteattr

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from quantities import (  # noqa: E402 - the line above finds it
    Reader,
    RobotError,
    beside,
    fields,
    is_number,
    read_json,
    read_text,
)

VERSION = 1
GRAVITY = 9.80665
#: The physics step, and how many make the firmware's millisecond.
SUBSTEPS = 2
STEP_S = 1e-3 / SUBSTEPS
SIDES = ("left", "right")
#: The sign that turns a rotation seen facing a motor's shaft into one about y: the left motor's
#: shaft points to +y and the right one's to -y.
COUNTERCLOCKWISE = {"left": 1.0, "right": -1.0}
_DIRECTIONS = {
    "forward": (1, 0, 0), "back": (-1, 0, 0), "left": (0, 1, 0), "right": (0, -1, 0),
    "up": (0, 0, 1), "down": (0, 0, -1),
}  # fmt: skip
#: How a sensor board may sit: where its X arrow and its component side (Z) point. Y follows,
#: the chip's axes being right-handed.
MOUNTINGS = tuple(
    f"x {x}, z {z}"
    for x in _DIRECTIONS
    for z in _DIRECTIONS
    if not np.dot(_DIRECTIONS[x], _DIRECTIONS[z])
)
_TURNS = ("clockwise", "counterclockwise")
_ROTOR = ("with the shaft", "against the shaft")
_COLUMNS = ("item", "mass_kg", "x_mm", "y_mm", "z_mm", "group")
_MAX_PARTS = 1000


@dataclass(frozen=True)
class Motor:
    """One gearmotor at its output shaft, with the driver that feeds it, in SI."""

    torque_constant: float
    back_emf_constant: float
    resistance: float
    driver_resistance: float
    gear_ratio: float
    rotor_inertia: float
    rotor_turns: str
    counts_per_turn: float
    friction_torque: float
    gear_play: float
    red_positive_turns: str
    a_leads_b_turning: str


@dataclass(frozen=True)
class Battery:
    """The pack: its voltage with no load, its resistance, and what the electronics draw."""

    voltage: float
    resistance: float
    logic_current: float


@dataclass(frozen=True)
class FirmwareSays:
    """What the design says of its firmware, to hold against what the drawing makes of it.

    None of it moves the simulated robot: a sense stated here that the wiring does not bear out
    is what the firmware's trace shows.
    """

    #: A variable that is 0 while every self-check passes: (symbol, type).
    self_check: tuple[str, str] | None
    #: The sensor's axes on the robot, as the firmware takes them.
    mounting: Any = None
    #: By side, 1 where the firmware sets IN1 high to roll that wheel forward, -1 for IN2.
    drives_forward: dict[str, int] | None = None
    #: By side, the firmware's own count: symbol, type, and 1 where it takes up as forward.
    counts: dict[str, tuple[str, str, int]] | None = None
    #: How often it reads the sensor and sets the motors, in seconds.
    update_period: float | None = None
    #: A variable that is 0 while it has switched its motors off: (symbol, type).
    motors_on: tuple[str, str] | None = None
    #: A variable that is 0 while it has given its inertial sensor up: (symbol, type).
    sensor_ready: tuple[str, str] | None = None


@dataclass(frozen=True)
class Robot:
    """The robot's values in SI, ready to simulate."""

    name: str
    body_mass: float
    body_centre: Any
    body_inertia: Any
    wheel_mass: float
    wheel_spin_inertia: float
    wheel_cross_inertia: float
    wheel_radius: float
    wheel_width: float
    half_track: float
    hulls: list[tuple[str, Any]]
    meshes: list[str]
    imu_place: Any
    imu_axes: Any
    #: The same axes as the board's mounting has them, without its small tilt in its seat.
    imu_mounted: Any
    imu_accel_zero: Any
    imu_gyro_zero: Any
    wheel_friction: float
    rolling_resistance: float
    body_friction: float
    contact_time: float
    motor: Motor
    battery: Battery
    motors: dict[str, str]
    analog: dict[str, float]
    firmware: FirmwareSays
    #: Every file the description names, by the name it gives it.
    files: dict[str, str]
    assumed: list[dict[str, Any]] = field(default_factory=list)

    @property
    def mass(self) -> float:
        """The whole robot's mass."""
        return self.body_mass + 2 * self.wheel_mass

    @property
    def rotor_cross(self) -> float:
        """J N of one rotor, negative where the gears turn it against its shaft.

        A rotor mounted in the body spins, about the wheels' axis, at the body's own rate
        ``w`` plus ``s N q``, with ``q`` the shaft's rate in the body, ``N`` the gear ratio and
        ``s`` 1 or -1 by the number of gear pairs, each of which turns the sense round. Its
        energy ``J (w + s N q)**2 / 2`` is ``J w**2 / 2``, which the motor's own mass gives the
        body, ``J N**2 q**2 / 2``, which is the shaft joint's armature, and the product
        ``s J N w q``, whose factor this is.
        """
        turns = 1 if self.motor.rotor_turns == "with the shaft" else -1
        return turns * self.motor.rotor_inertia * self.motor.gear_ratio

    def pendulum(self) -> tuple[Any, float]:
        """The upright robot rolling without slip, as a planar pendulum.

        Returns:
            The mass matrix in (the wheels' angle over the ground, the body's tilt), the rotors
            included, and the height of the body's centre of mass over the wheels' axis.
        """
        radius, height = self.wheel_radius, float(self.body_centre[2])
        rotors = 2 * self.motor.rotor_inertia * self.motor.gear_ratio**2
        crossed = 2 * self.rotor_cross
        rolling = self.mass * radius**2 + 2 * self.wheel_spin_inertia + rotors
        both = self.body_mass * radius * height - rotors + crossed
        ahead = float(self.body_centre[0])
        tilting = self.body_inertia[1][1] + self.body_mass * (height**2 + ahead**2) + rotors
        tilting -= 2 * crossed
        return np.array([[rolling, both], [both, tilting]]), height


def _own_inertia(reader: Reader, given: Any, where: str, mass: float) -> Any:
    """A part's inertia about its own centre of mass, along the robot's axes."""
    if isinstance(given, dict) and "inertia" in given:
        fields(given, where, ("inertia",))
        found = np.array(reader.numbers(given["inertia"], f"{where}.inertia", "inertia", (3, 3)))
        if not np.allclose(found, found.T, atol=1e-12):
            raise RobotError(f"{where}.inertia is not symmetric")
        return found
    if isinstance(given, dict) and "box" in given:
        fields(given, where, ("box",))
        x, y, z = reader.numbers(given["box"], f"{where}.box", "length", (3,))
        return np.diag([y * y + z * z, x * x + z * z, x * x + y * y]) * mass / 12
    fields(given, where, ("cylinder_along_y",))
    radius, length = reader.numbers(
        given["cylinder_along_y"], f"{where}.cylinder_along_y", "length", (2,)
    )
    across = mass * (3 * radius**2 + length**2) / 12
    return np.diag([across, mass * radius**2 / 2, across])


def _parts(path: str, left_out: list[str]) -> list[tuple[str, float, Any, str]]:
    """The parts list's rows: item, mass, place, and the group it moves with."""
    rows = list(csv.reader(io.StringIO(read_text(path, "parts list")), delimiter="\t"))
    if not rows or any(name not in rows[0] for name in _COLUMNS):
        raise RobotError(f"the parts list has not the columns {', '.join(_COLUMNS)}")
    if len(rows) - 1 > _MAX_PARTS:
        raise RobotError(f"the parts list holds more than {_MAX_PARTS} parts")
    at = {name: rows[0].index(name) for name in _COLUMNS}
    found = []
    missing = set(left_out)
    for number, row in enumerate(rows[1:], start=2):
        if len(row) != len(rows[0]):
            raise RobotError(f"the parts list's line {number} has not every column")
        item, group = row[at["item"]], row[at["group"]]
        if group not in ("body", "wheel"):
            raise RobotError(f"the parts list's line {number} moves with {group!r}")
        try:
            mass, *place = (float(row[at[name]]) for name in _COLUMNS[1:5])
        except ValueError:
            raise RobotError(f"the parts list's line {number} is not all numbers") from None
        if not all(map(is_number, (mass, *place))) or mass <= 0:
            raise RobotError(f"the parts list's line {number} has no mass or place")
        if item in left_out:
            missing.discard(item)
            continue
        found.append((item, mass, np.array(place) * 1e-3, group))
    if missing:
        raise RobotError(f"the parts list holds no {', '.join(sorted(missing))} to leave out")
    return found


def mounted(words: str) -> Any:
    """The sensor's x, y and z axes on the robot's own, from one of ``MOUNTINGS``."""
    x, z = (np.array(_DIRECTIONS[part.split()[1]], dtype=float) for part in words.split(", "))
    return np.array([x, np.cross(z, x), z])


def _symbol(reader: Reader, given: Any, where: str) -> tuple[str, str] | None:
    """A variable of the firmware as (symbol, type), or None where the design says it has none."""
    text = reader.text(given, where)
    if text == "none":
        return None
    symbol, colon, kind = text.rpartition(":")
    if not colon or not symbol:
        raise RobotError(f"{where}.value is neither SYMBOL:TYPE nor none")
    return symbol, kind


def _firmware(reader: Reader, raw: Any) -> FirmwareSays:
    given = fields(
        raw,
        "firmware",
        ("self_check",),
        ("mounting", "drives_forward", "counts", "update_period", "motors_on", "sensor_ready"),
    )

    def stated(value: Any, where: str, allowed: tuple[str, ...]) -> str:
        if isinstance(value, dict) and "assumed" in value:
            raise RobotError(f"{where} is what the firmware does: it is stated, not assumed")
        return reader.choice(value, where, allowed)

    drives = counts = None
    if "drives_forward" in given:
        sides = fields(given["drives_forward"], "firmware.drives_forward", SIDES)
        drives = {
            side: 1
            if stated(v, f"firmware.drives_forward.{side}", ("IN1 high", "IN2 high")) == "IN1 high"
            else -1
            for side, v in sides.items()
        }
    if "counts" in given:
        counts = {}
        for side, count in fields(given["counts"], "firmware.counts", SIDES).items():
            where = f"firmware.counts.{side}"
            fields(count, where, ("variable", "rolling_forward"))
            variable = _symbol(reader, count["variable"], f"{where}.variable")
            if variable is None:
                raise RobotError(f"{where}.variable names no variable")
            up = stated(count["rolling_forward"], f"{where}.rolling_forward", ("up", "down"))
            counts[side] = (*variable, 1 if up == "up" else -1)
    return FirmwareSays(
        self_check=_symbol(reader, given["self_check"], "firmware.self_check"),
        mounting=mounted(stated(given["mounting"], "firmware.mounting", MOUNTINGS))
        if "mounting" in given
        else None,
        drives_forward=drives,
        counts=counts,
        update_period=reader.number(
            given["update_period"], "firmware.update_period", "time", above=True
        )
        if "update_period" in given
        else None,
        motors_on=_symbol(reader, given["motors_on"], "firmware.motors_on")
        if "motors_on" in given
        else None,
        sensor_ready=_symbol(reader, given["sensor_ready"], "firmware.sensor_ready")
        if "sensor_ready" in given
        else None,
    )


def _together(items: list[tuple[float, Any, Any]]) -> tuple[float, Any, Any]:
    """Mass, centre of mass, and inertia about it, of (mass, place, own inertia) items."""
    mass = sum(m for m, _, _ in items)
    centre = sum(m * place for m, place, _ in items) / mass
    inertia = np.zeros((3, 3))
    for m, place, own in items:
        arm = place - centre
        inertia += own + m * (arm @ arm * np.eye(3) - np.outer(arm, arm))
    return mass, centre, inertia


def read_robot(path: str, overrides: dict[str, float | str] | None = None) -> Robot:
    """The robot described at ``path``, with assumed values replaced by ``overrides``."""
    reader = Reader(overrides)
    raw = fields(
        read_json(path, "description"),
        "robot",
        ("robotsim_robot", "name", "parts", "wheels", "contacts", "imu", "motor", "motors",
         "battery", "firmware"),
        ("own", "meshes", "analog", "weight_ahead"),
    )  # fmt: skip
    if raw["robotsim_robot"] != VERSION:
        raise RobotError(f"robot.robotsim_robot is not {VERSION}")
    if not isinstance(raw["name"], str) or not raw["name"]:
        raise RobotError("robot.name is empty")

    listed = fields(raw["parts"], "parts", ("file",), ("leave_out",))
    leave_out = listed.get("leave_out", [])
    if not isinstance(leave_out, list) or not all(isinstance(n, str) for n in leave_out):
        raise RobotError("parts.leave_out is not a list of items")
    parts_file = beside(path, listed["file"], "parts.file")
    parts = _parts(parts_file, leave_out)
    own_given = raw.get("own", {})
    if not isinstance(own_given, dict):
        raise RobotError("own is not an object")
    unknown = set(own_given) - {item for item, *_ in parts}
    if unknown:
        raise RobotError(f"own names {', '.join(sorted(unknown))}, not in the parts list")
    items = {"body": [], "left": [], "right": []}  # type: dict[str, list[tuple[float, Any, Any]]]
    for item, mass, place, group in parts:
        own = np.zeros((3, 3))
        if item in own_given:
            own = _own_inertia(reader, own_given[item], f"own.{item}", mass)
        where = group if group == "body" else "left" if place[1] > 0 else "right"
        items[where].append((mass, place, own))
    if not all(items.values()):
        raise RobotError("the parts list holds no body, or no wheel on one side (y left)")
    body_mass, body_centre, body_inertia = _together(items["body"])
    if "weight_ahead" in raw:
        # The parts as built: their common weight, further forward than the list puts it.
        ahead = reader.number(raw["weight_ahead"], "weight_ahead", "length", low=-math.inf)
        body_centre = body_centre + np.array([ahead, 0, 0])
    wheels = [_together(items[side]) for side in SIDES]
    if abs(wheels[0][0] - wheels[1][0]) > 0.01 * wheels[0][0]:
        raise RobotError("the two wheels do not weigh the same")
    for _, centre, _ in wheels:
        if math.hypot(centre[0], centre[2]) > 1e-3:
            raise RobotError("a wheel's centre of mass is more than 1 mm off the axis")

    given = fields(
        raw["wheels"], "wheels", ("radius", "width", "track", "friction", "rolling_resistance")
    )
    contacts = fields(raw["contacts"], "contacts", ("hulls", "friction", "stiffness_time"))
    hulls = []
    if not isinstance(contacts["hulls"], dict) or not contacts["hulls"]:
        raise RobotError("contacts.hulls is not an object with a shape")
    for name, corners in contacts["hulls"].items():
        points = np.array(reader.numbers(corners, f"contacts.hulls.{name}", "length", (0, 3)))
        if len(points) < 4 or np.linalg.matrix_rank(points - points[0], tol=1e-6) < 3:
            raise RobotError(f"contacts.hulls.{name} is not a solid: four corners at least")
        hulls.append((name, points))
    names = raw.get("meshes", [])
    if not isinstance(names, list):
        raise RobotError("meshes is not a list of files")
    meshes = [beside(path, name, f"meshes[{i}]") for i, name in enumerate(names)]

    imu = fields(raw["imu"], "imu", ("place", "mounting"), ("accel_zero", "gyro_zero", "tilted"))
    axes = mounted(reader.choice(imu["mounting"], "imu.mounting", MOUNTINGS))
    # Turned about the robot's y axis so that the edge toward its front sits higher.
    raised = (
        reader.number(imu["tilted"], "imu.tilted", "angle", low=-math.inf)
        if "tilted" in imu
        else 0.0
    )
    up = np.array(
        [
            [math.cos(raised), 0, -math.sin(raised)],
            [0, 1, 0],
            [math.sin(raised), 0, math.cos(raised)],
        ]
    )

    def zero(name: str, dimension: str) -> Any:
        """The sensor's reading at rest on each of its axes; none where nothing is said."""
        given = fields(imu.get(name, {}), f"imu.{name}", (), ("x", "y", "z"))
        return np.array(
            [
                reader.number(given[a], f"imu.{name}.{a}", dimension, low=-math.inf)
                if a in given
                else 0.0
                for a in "xyz"
            ]
        )

    motor = fields(
        raw["motor"],
        "motor",
        ("torque_constant", "back_emf_constant", "resistance", "driver_resistance", "gear_ratio",
         "rotor_inertia", "rotor_turns", "counts_per_turn", "friction_torque", "gear_play",
         "red_positive_turns", "a_leads_b_turning"),
    )  # fmt: skip
    battery = fields(raw["battery"], "battery", ("voltage", "resistance", "logic_current"))
    sides = fields(raw["motors"], "motors", tuple(raw["motors"]) if raw["motors"] else ())
    analog = raw.get("analog", {})
    if not isinstance(analog, dict):
        raise RobotError("analog is not an object")
    number = reader.number
    robot = Robot(
        name=raw["name"],
        body_mass=body_mass,
        body_centre=body_centre,
        body_inertia=body_inertia,
        wheel_mass=wheels[0][0],
        wheel_spin_inertia=float((wheels[0][2][1][1] + wheels[1][2][1][1]) / 2),
        wheel_cross_inertia=float(np.mean([w[2][k][k] for w in wheels for k in (0, 2)])),
        wheel_radius=number(given["radius"], "wheels.radius", "length", above=True),
        wheel_width=number(given["width"], "wheels.width", "length", above=True),
        half_track=number(given["track"], "wheels.track", "length", above=True) / 2,
        hulls=hulls,
        meshes=meshes,
        imu_place=np.array(reader.numbers(imu["place"], "imu.place", "length", (3,))),
        imu_axes=axes @ up.T,
        imu_mounted=axes,
        imu_accel_zero=zero("accel_zero", "acceleration"),
        imu_gyro_zero=zero("gyro_zero", "angular rate"),
        wheel_friction=number(given["friction"], "wheels.friction", "number"),
        rolling_resistance=number(
            given["rolling_resistance"], "wheels.rolling_resistance", "number"
        ),
        body_friction=number(contacts["friction"], "contacts.friction", "number"),
        contact_time=number(
            contacts["stiffness_time"], "contacts.stiffness_time", "time", low=2 * STEP_S
        ),
        motor=Motor(
            torque_constant=number(
                motor["torque_constant"], "motor.torque_constant", "torque constant", above=True
            ),
            back_emf_constant=number(
                motor["back_emf_constant"],
                "motor.back_emf_constant",
                "back-EMF constant",
                above=True,
            ),
            resistance=number(motor["resistance"], "motor.resistance", "resistance", above=True),
            driver_resistance=number(
                motor["driver_resistance"], "motor.driver_resistance", "resistance"
            ),
            gear_ratio=number(motor["gear_ratio"], "motor.gear_ratio", "number", above=True),
            rotor_inertia=number(motor["rotor_inertia"], "motor.rotor_inertia", "inertia"),
            rotor_turns=reader.choice(motor["rotor_turns"], "motor.rotor_turns", _ROTOR),
            counts_per_turn=number(
                motor["counts_per_turn"], "motor.counts_per_turn", "number", above=True
            ),
            friction_torque=number(motor["friction_torque"], "motor.friction_torque", "torque"),
            gear_play=number(motor["gear_play"], "motor.gear_play", "angle"),
            red_positive_turns=reader.choice(
                motor["red_positive_turns"], "motor.red_positive_turns", _TURNS
            ),
            a_leads_b_turning=reader.choice(
                motor["a_leads_b_turning"], "motor.a_leads_b_turning", _TURNS
            ),
        ),
        battery=Battery(
            voltage=number(battery["voltage"], "battery.voltage", "voltage", above=True),
            resistance=number(battery["resistance"], "battery.resistance", "resistance"),
            logic_current=number(battery["logic_current"], "battery.logic_current", "current"),
        ),
        motors={ref: reader.choice(side, f"motors.{ref}", SIDES) for ref, side in sides.items()},
        analog={net: number(v, f"analog.{net}", "voltage") for net, v in analog.items()},
        firmware=_firmware(reader, raw["firmware"]),
        files={listed["file"]: parts_file, **dict(zip(names, meshes, strict=True))},
        assumed=reader.assumed,
    )
    reader.finish()
    return robot


def _row(values: Any) -> str:
    return " ".join(f"{float(v):.9g}" for v in values)


def model_xml(robot: Robot) -> str:
    """The robot on a level floor as MuJoCo's XML."""
    inertia = robot.body_inertia
    full = (inertia[0][0], inertia[1][1], inertia[2][2], inertia[0][1], inertia[0][2],
            inertia[1][2])  # fmt: skip
    assets = [
        f'<mesh name="hull {i}" vertex="{_row(points.reshape(-1))}"/>'
        for i, (_, points) in enumerate(robot.hulls)
    ]
    assets += [
        f'<mesh name="shape {i}" file={quoteattr(path)} scale="0.001 0.001 0.001"/>'
        for i, path in enumerate(robot.meshes)
    ]
    soft = f'solref="{robot.contact_time:.9g} 1"'
    drawn = [
        f'<geom type="mesh" mesh="shape {i}" contype="0" conaffinity="0" mass="0" group="1"/>'
        for i in range(len(robot.meshes))
    ]
    touching = [
        f'<geom name={quoteattr(name)} type="mesh" mesh="hull {i}" mass="0" '
        f'friction="{robot.body_friction:.9g}" priority="1" {soft} group="3"/>'
        for i, (name, _) in enumerate(robot.hulls)
    ]
    motor = robot.motor
    # Sliding, turning on the spot (MuJoCo's own small figure), and rolling: the last is the
    # moment a wheel's load resists with, by its resistance coefficient, per newton.
    rubbing = (robot.wheel_friction, 0.005, robot.rolling_resistance * robot.wheel_radius)
    wheels = []
    for side in SIDES:
        y = COUNTERCLOCKWISE[side] * robot.half_track
        across, spin = robot.wheel_cross_inertia, robot.wheel_spin_inertia
        inside = (
            f'<inertial pos="0 0 0" mass="{robot.wheel_mass:.9g}" '
            f'diaginertia="{_row((across, spin, across))}"/>'
            f'<geom name="{side} wheel" type="cylinder" zaxis="0 1 0" mass="0" '
            f'size="{_row((robot.wheel_radius, robot.wheel_width / 2))}" '
            f'condim="6" friction="{_row(rubbing)}" priority="1" {soft}/>'
        )
        shaft = (
            f'<joint name="{side} shaft" axis="0 1 0" '
            f'armature="{motor.rotor_inertia * motor.gear_ratio**2:.9g}" '
            f'frictionloss="{motor.friction_torque:.9g}"/>'
        )
        if motor.gear_play:
            half = motor.gear_play / 2
            # The shaft alone has no mass but its rotor; MuJoCo wants a little on a moving body.
            inside = (
                '<inertial pos="0 0 0" mass="1e-6" diaginertia="1e-9 1e-9 1e-9"/>'
                f'{shaft}<body name="{side} wheel"><joint name="{side} play" axis="0 1 0" '
                f'limited="true" range="{_row((-half, half))}" solreflimit="{4 * STEP_S:.9g} 1"/>'
                f"{inside}</body>"
            )
        else:
            inside = shaft + inside
        name = f"{side} shaft" if motor.gear_play else f"{side} wheel"
        wheels.append(f'<body name="{name}" pos="0 {y:.9g} 0">{inside}</body>')
    # The inertial sensor reads along the chip's own axes.
    turned = f'xyaxes="{_row((*robot.imu_axes[0], *robot.imu_axes[1]))}"'
    return (
        '<mujoco model="balancing robot"><compiler angle="radian" balanceinertia="true"/>'
        f'<option timestep="{STEP_S:.9g}" gravity="0 0 {-GRAVITY}" integrator="implicitfast">'
        '<flag energy="enable"/></option>'
        f"<asset>{''.join(assets)}</asset><worldbody>"
        '<geom name="floor" type="plane" size="50 50 0.1"/>'
        f'<body name="body" pos="0 0 {robot.wheel_radius:.9g}"><freejoint name="body"/>'
        f'<inertial pos="{_row(robot.body_centre)}" mass="{robot.body_mass:.9g}" '
        f'fullinertia="{_row(full)}"/>{"".join(drawn)}{"".join(touching)}'
        f'<site name="imu" pos="{_row(robot.imu_place)}" {turned}/>{"".join(wheels)}</body>'
        '</worldbody><sensor><accelerometer name="accel" site="imu"/>'
        '<gyro name="gyro" site="imu"/></sensor></mujoco>'
    )
