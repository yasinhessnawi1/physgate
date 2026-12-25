"""The simulated robot's body, motors and pack against what can be worked out by hand.

The robot is the tests' own (``robot_fixture``). Its masses and the angle it comes to rest at
follow from its parts list and its bumpers' corners; its motion upright is held to the equations
of a wheeled pendulum, written here a second time and integrated without MuJoCo; its motors
and pack to Ohm's law.
"""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import pytest
from robot_fixture import PARTS, ROBOT, assumed, stated, tetrahedron, way, write_robot
from robotsim_rig import ask

pytestmark = pytest.mark.integration

G = 9.80665
#: The robot's own figures, from its parts: masses in kg, lengths in m.
BODY, WHEEL, RADIUS = 0.6, 0.03, 0.04
HEIGHT = (0.3 * 0.060 + 0.12 * 0.090) / BODY
PITCH = (
    0.3 * (0.040**2 + 0.120**2) / 12
    + 0.3 * (0.060 - HEIGHT) ** 2
    + 0.12 * (0.090 - HEIGHT) ** 2
    + 0.18 * HEIGHT**2
)
SPIN = WHEEL * RADIUS**2 / 2


def _robot(where: Path, **changed: Any) -> Path:
    """The robot with some of its fields replaced, a dotted name reaching inside one."""
    robot = copy.deepcopy(ROBOT)
    parts = changed.pop("parts_text", PARTS)
    for name, value in changed.items():
        at = robot
        *path, last = name.split("__")
        for step in path:
            at = at[step]
        at[last] = value
    return write_robot(where, robot, parts=parts)[0]


# ---- masses and motors by hand ----------------------------------------------------------------


def test_the_robot_is_put_together_from_its_parts_list(tmp_path: Path) -> None:
    found = ask(
        """
robot = read_robot(sys.argv[2])
machine = Machine(robot)
body = machine.model.body("body")
out({"mass": robot.mass, "centre": robot.body_centre.tolist(), "pitch": robot.body_inertia[1][1],
     "spin": robot.wheel_spin_inertia, "model_mass": float(machine.model.body_mass.sum()),
     "model_centre": body.ipos.tolist(), "assumed": [a["what"] for a in robot.assumed]})
""",
        _robot(tmp_path),
    )
    assert found["mass"] == pytest.approx(BODY + 2 * WHEEL)
    assert found["model_mass"] == pytest.approx(found["mass"])
    assert found["centre"] == pytest.approx([0, 0, HEIGHT])
    assert found["model_centre"] == pytest.approx([0, 0, HEIGHT])
    assert found["pitch"] == pytest.approx(PITCH)
    assert found["spin"] == pytest.approx(SPIN)
    # Every value nobody stated is listed, and nothing the design states is.
    assert set(found["assumed"]) == {
        "wheels.friction", "wheels.rolling_resistance", "contacts.friction",
        "contacts.stiffness_time", "imu.mounting", "motor.rotor_inertia",
        "motor.friction_torque", "motor.gear_play", "motor.red_positive_turns",
        "motor.a_leads_b_turning", "battery.resistance",
    }  # fmt: skip


def test_the_motors_and_the_pack_follow_ohm_s_law(tmp_path: Path) -> None:
    found = ask(
        """
robot = read_robot(sys.argv[2])
def at(driven, closed, rates):
    current, pack = currents(robot, driven, closed, rates)
    return [*current.tolist(), pack]
full = {"left": 1.0, "right": -1.0}
half = {"left": 0.5, "right": 0.0}
out({"stalled": at(full, SHORTED, [0, 0]), "running": at(full, SHORTED, [14, -14]),
     "half": at(half, SHORTED, [0, 0]), "shorted": at(FREE, SHORTED, [3, 0]),
     "free": at(FREE, FREE, [3, 3])})
""",
        _robot(tmp_path),
    )
    winding, pack, volts, logic = 7.0, 0.1, 7.4, 0.1
    stalled = (volts - pack * logic) / (winding + 2 * pack)
    assert found["stalled"] == pytest.approx([stalled, -stalled, stalled * winding])
    running = (volts - pack * logic - 0.5 * 14) / (winding + 2 * pack)
    assert found["running"][:2] == pytest.approx([running, -running])
    # Half the time on the pack is half its voltage, and half the current drawn from it.
    half = 0.5 * (volts - pack * logic) / (winding + 0.25 * pack)
    assert found["half"] == pytest.approx([half, 0, volts - pack * (logic + half / 2)])
    assert found["shorted"] == pytest.approx([-0.5 * 3 / winding, 0, volts - pack * logic])
    assert found["free"] == pytest.approx([0, 0, volts - pack * logic])


# ---- falling and coming to rest ---------------------------------------------------------------


@pytest.fixture(scope="module")
def fall(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Five seconds with the motors off, let go two degrees forward."""
    found = ask(
        """
machine = Machine(read_robot(sys.argv[2]), math.radians(2))
tilt, energy, touching = [machine.tilt()], [machine.energy()], [[]]
for _ in range(5000):
    machine.advance(FREE, FREE)
    tilt.append(machine.tilt())
    energy.append(machine.energy())
    touching.append(machine.touching())
out({"tilt": tilt, "energy": energy, "touching": touching})
""",
        _robot(tmp_path_factory.mktemp("fall")),
    )
    assert isinstance(found, dict)
    return found


def _landing(fall: dict[str, Any]) -> int:
    landed = [step for step, touched in enumerate(fall["touching"]) if touched]
    assert landed, "the body never touched the floor"
    return landed[0]


def test_with_its_motors_off_it_falls_and_rests_on_its_bumper(fall: dict[str, Any]) -> None:
    hit = _landing(fall)
    assert fall["touching"][hit] == fall["touching"][-1] == ["front bumper"]
    assert all(b > a for a, b in zip(fall["tilt"][1:hit], fall["tilt"][2:hit], strict=False))
    # It rests where the bumper's lower outer edge, 60 mm out and 10 mm down, meets the floor:
    # 40 = 60 sin(tilt) + 10 cos(tilt). The floor gives by a fraction of a millimetre in 60.
    rest = math.degrees(math.asin(40 / math.hypot(60, 10)) - math.atan2(10, 60))
    last = [math.degrees(tilt) for tilt in fall["tilt"][-1000:]]
    assert max(last) - min(last) < 0.01
    assert last[-1] == pytest.approx(rest, abs=0.5)


def test_falling_makes_no_energy(fall: dict[str, Any]) -> None:
    energy = fall["energy"]
    hit = _landing(fall)
    lost = energy[0] - energy[-1]
    # What the fall gives up is the weight's drop from two degrees to where it rests.
    drop = BODY * G * HEIGHT * (math.cos(math.radians(2)) - math.cos(fall["tilt"][-1]))
    assert lost == pytest.approx(drop, rel=0.02)
    # Nothing takes energy before the bumper lands (the motors are off, rolling is free): what
    # is lost by then is the solver's, held to a hundredth of the fall's.
    assert abs(energy[hit - 1] - energy[0]) < 0.01 * lost
    # The floor is a stiff damped spring whose own energy is not in the sum: it may hand back
    # what it stored at the landing, a small part of the fall, and never more than there was.
    least, most_back = energy[0], 0.0
    for value in energy:
        least = min(least, value)
        most_back = max(most_back, value - least)
    assert most_back < 0.1 * lost
    assert max(energy) <= energy[0] + 1e-6


# ---- upright, against the pendulum's own equations --------------------------------------------

GAINS = (65.0, 7.0, 0.6, 0.9)
FOLLOW = """
robot = read_robot(sys.argv[2], {"battery.resistance": 0.0})
machine = Machine(robot, float(sys.argv[3]))
gains = json.loads(sys.argv[4])
kind, size = sys.argv[5], float(sys.argv[6])
seen = []
for step in range(3000):
    if step == 1000 and size:
        (machine.push if kind == "push" else machine.spin_body)(size)
    shaft = [float(machine.data.qpos[at]) for at in machine.shaft_at]
    rate = [float(machine.data.qvel[at]) for at in machine.shaft_rate]
    state = (machine.tilt(), machine.tilt_rate(), sum(shaft) / 2, sum(rate) / 2)
    seen.append(state[0])
    volts = sum(g * s for g, s in zip(gains, state))
    share = max(-1.0, min(1.0, volts / 7.4))
    machine.advance({"left": share, "right": -share}, SHORTED)
out(seen)
"""


def _pendulum(
    tilt: float,
    kind: str,
    size: float,
    *,
    rotor: float = 6e-7,
    ratio: float = 34.0,
    turns: float = 1.0,
    closed: bool = True,
    steps: int = 3000,
) -> list[float]:
    """The same run on the equations of a wheeled pendulum rolling without slip.

    ``phi`` is the wheels' angle over the ground and ``theta`` the body's tilt. Each motor's
    rotor spins at ``theta' + turns * ratio * (phi' - theta')``, ``turns`` 1 or -1 by the gears;
    0 leaves the product of its two parts out. Fourth-order Runge-Kutta.
    """
    rotors = 2 * rotor * ratio**2
    crossed = 2 * rotor * ratio * turns
    rolling = (BODY + 2 * WHEEL) * RADIUS**2 + 2 * SPIN + rotors
    tilting = PITCH + BODY * HEIGHT**2 + rotors - 2 * crossed
    lever = BODY * RADIUS * HEIGHT

    def solve(theta: float, first: float, second: float) -> tuple[float, float]:
        both = lever * math.cos(theta) - rotors + crossed
        size = rolling * tilting - both * both
        return (tilting * first - both * second) / size, (rolling * second - both * first) / size

    def change(state: tuple[float, ...], share: float) -> tuple[float, ...]:
        _, theta, phi_rate, theta_rate = state
        torque = 2 * 0.25 * (share * 7.4 - 0.5 * (phi_rate - theta_rate)) / 7.0 * closed
        turning = lever * math.sin(theta) * theta_rate**2
        weight = BODY * G * HEIGHT * math.sin(theta)
        return phi_rate, theta_rate, *solve(theta, torque + turning, weight - torque)

    state: tuple[float, ...] = (tilt, tilt, 0.0, 0.0)
    seen = []
    step_s = 1e-3
    for step in range(steps):
        if step == 1000 and size:
            phi, theta, phi_rate, theta_rate = state
            if kind == "push":
                gained = solve(0.0, RADIUS, HEIGHT)
                state = (phi, theta, phi_rate + size * gained[0] / gained[1], theta_rate + size)
            else:
                state = (phi, theta, phi_rate, theta_rate + size)
        phi, theta, phi_rate, theta_rate = state
        seen.append(theta)
        volts = sum(
            g * s
            for g, s in zip(
                GAINS, (theta, theta_rate, phi - theta, phi_rate - theta_rate), strict=True
            )
        )
        share = max(-1.0, min(1.0, volts / 7.4))

        def ahead(slope: tuple[float, ...], by: float) -> tuple[float, ...]:
            return tuple(s + by * d for s, d in zip(state, slope, strict=True))  # noqa: B023

        one = change(state, share)
        two = change(ahead(one, step_s / 2), share)
        three = change(ahead(two, step_s / 2), share)
        four = change(ahead(three, step_s), share)
        mean = tuple(
            (a + 2 * b + 2 * c + d) / 6 for a, b, c, d in zip(one, two, three, four, strict=True)
        )
        state = ahead(mean, step_s)
    return seen


@pytest.mark.parametrize(
    ("tilt", "kind", "size"), [(0.05, "push", 0.0), (0.0, "push", 1.4), (0.0, "spin", 2.4)]
)
def test_upright_it_moves_as_a_wheeled_pendulum_under_the_same_law(
    tmp_path: Path, tilt: float, kind: str, size: float
) -> None:
    found = ask(FOLLOW, _robot(tmp_path), str(tilt), str(list(GAINS)), kind, str(size))
    expected = _pendulum(tilt, kind, size)
    assert len(found) == len(expected) == 3000
    largest = max(map(abs, expected))
    assert largest > math.radians(1.5), "the run must move for the comparison to say anything"
    # The equations roll without slip on a rigid floor and take the push at once; MuJoCo's
    # floor gives a little and takes the push over two milliseconds. A twentieth covers both.
    apart = max(abs(a - b) for a, b in zip(found, expected, strict=True))
    assert apart < 0.05 * largest
    assert max(map(abs, found)) == pytest.approx(largest, rel=0.03)


def test_a_rotor_s_spin_pushes_back_on_the_body_the_way_its_gears_turn_it(tmp_path: Path) -> None:
    """Falling with its motors off, the body and a heavy rotor turn each other.

    The rotor and the gear are chosen so that the way it turns decides the fall's pace.
    """
    script = """
machine = Machine(read_robot(sys.argv[2]), 0.02)
seen = []
for _ in range(900):
    seen.append(machine.tilt())
    machine.advance(FREE, FREE)
out(seen)
"""
    ways = {"with the shaft": 1.0, "against the shaft": -1.0}
    expected = {
        turns: _pendulum(
            0.02, "push", 0.0, turns=turns, rotor=2e-5, ratio=5, closed=False, steps=900
        )
        for turns in (-1, 0, 1)
    }
    for words, turns in ways.items():
        found = ask(
            script,
            _robot(
                tmp_path / words.split()[0],
                motor__rotor_inertia=stated(2e-5, "kg*m**2"),
                motor__gear_ratio=stated(5, "1"),
                motor__rotor_turns={"value": words, "source": "a test"},
            ),
        )
        # Up to twenty degrees, well before the bumper lands.
        upto = next(i for i, tilt in enumerate(expected[int(turns)]) if tilt > 0.35)

        def apart(other: float) -> float:
            pairs = zip(found[:upto], expected[int(other)][:upto], strict=True)  # noqa: B023
            return float(max(abs(a - b) for a, b in pairs))

        assert apart(turns) < 0.004
        assert apart(0) > 5 * apart(turns) and apart(-turns) > 5 * apart(turns)


def test_in_the_air_the_motors_change_nothing_of_the_whole_spin(tmp_path: Path) -> None:
    """Off the floor the robot keeps its angular momentum in space, its rotors' share included."""
    found = ask(
        """
import mujoco, numpy as np
machine = Machine(read_robot(sys.argv[2]))
data, model = machine.data, machine.model
data.qpos[2] = 100.0
data.qvel[3:6] = [2.0, 1.0, 3.0]
machine.settled()
def spin():
    mujoco.mj_subtreeVel(model, data)
    turning = float(data.qvel[machine.shaft_rate].sum()) * 2e-5 * 5
    rotors = data.xmat[machine.body].reshape(3, 3) @ np.array([0, turning, 0])
    return data.subtree_angmom[machine.body].copy(), rotors
first, last = [], []
body, rotors = spin()
first = [body.tolist(), (body + rotors).tolist()]
for _ in range(300):
    machine.advance({"left": 0.8, "right": -0.5}, SHORTED)
body, rotors = spin()
out([first, [body.tolist(), (body + rotors).tolist()]])
""",
        _robot(
            tmp_path,
            motor__rotor_inertia=stated(2e-5, "kg*m**2"),
            motor__gear_ratio=stated(5, "1"),
        ),
    )
    (body, whole), (body_after, whole_after) = found
    moved = max(abs(a - b) for a, b in zip(body, body_after, strict=True))
    kept = max(abs(a - b) for a, b in zip(whole, whole_after, strict=True))
    assert moved > 5e-4, "the rotors must take a share of the spin worth measuring"
    assert kept < 0.02 * moved


# ---- which way things turn --------------------------------------------------------------------

DRIVE = """
machine = Machine(read_robot(sys.argv[2]))
driven = dict(zip(("left", "right"), json.loads(sys.argv[3])))
for _ in range(150):
    machine.advance(driven, SHORTED)
out({"shafts": [float(machine.data.qpos[at]) for at in machine.shaft_at],
     "counts": machine.counts(), "heading": machine.heading()})
"""


def test_each_motor_turns_its_wheel_the_way_its_side_and_its_leads_say(tmp_path: Path) -> None:
    # The two shafts point opposite ways, so one polarity on both turns the robot on the spot:
    # counterclockwise seen facing each shaft is forward on the left and backward on the right.
    found = ask(DRIVE, _robot(tmp_path / "a"), "[0.3, 0.3]")
    assert found["shafts"][0] > 0.05 and found["shafts"][1] < -0.05
    assert found["heading"] < -0.01, "left wheel forward, right wheel back: it turns right"
    assert found["counts"]["left"] > 10 and found["counts"]["right"] > 10
    turned = ask(
        DRIVE,
        _robot(
            tmp_path / "b",
            motor__red_positive_turns=way("clockwise", "counterclockwise"),
            motor__a_leads_b_turning=way("clockwise", "counterclockwise"),
        ),
        "[0.3, 0.3]",
    )
    assert turned["heading"] > 0.01
    assert turned["counts"]["left"] > 10 and turned["counts"]["right"] > 10


def test_an_encoder_counts_its_shaft_s_turn_against_the_body(tmp_path: Path) -> None:
    found = ask(DRIVE, _robot(tmp_path), "[0.3, -0.3]")
    per_radian = 1632 / (2 * math.pi)
    assert found["counts"]["left"] == math.floor(found["shafts"][0] * per_radian)
    assert found["counts"]["right"] == math.floor(-found["shafts"][1] * per_radian)


def test_the_weight_may_sit_ahead_of_where_the_parts_list_puts_it(tmp_path: Path) -> None:
    script = """
seen = [read_robot(sys.argv[2], given) for given in ({}, {"weight_ahead": 5.0})]
out([[one.body_centre.tolist(), one.body_mass, one.body_inertia.tolist()] for one in seen])
"""
    path = _robot(tmp_path, weight_ahead=assumed(0, "mm", -5, 5))
    (place, *same), (moved, *still) = ask(script, path)
    assert moved == pytest.approx([place[0] + 0.005, *place[1:]], abs=1e-12)
    assert still == same


def test_the_inertial_sensor_reads_gravity_and_turning_on_its_own_axes(tmp_path: Path) -> None:
    script = """
machine = Machine(read_robot(sys.argv[2]), math.radians(10))
held = machine.imu_held()
machine.spin_body(0.5)
out({"held": held, "turning": machine.imu()[1]})
"""
    found = ask(script, _robot(tmp_path / "a"))
    tilt = math.radians(10)
    assert found["held"][0] == pytest.approx([-math.sin(tilt), 0, math.cos(tilt)], abs=1e-9)
    assert found["held"][1] == [0, 0, 0]
    assert found["turning"] == pytest.approx([0, math.degrees(0.5), 0], abs=1e-6)
    # The same sensor turned a quarter to the left, with a zero level of its own.
    turned = _robot(
        tmp_path / "b",
        imu__gyro_zero={"z": assumed(0, "deg/s", -20, 20)},
        imu__accel_zero={"x": assumed(0, "m/s**2", -1, 1)},
    )
    set_so = (
        """{"imu.mounting": "x left, z up", "imu.gyro_zero.z": 3.0, "imu.accel_zero.x": 0.980665}"""
    )
    found = ask(script.replace("sys.argv[2])", f"sys.argv[2], {set_so})"), turned)
    assert found["held"][0] == pytest.approx([0.1, math.sin(tilt), math.cos(tilt)], abs=1e-9)
    assert found["turning"] == pytest.approx([math.degrees(0.5), 0, 3], abs=1e-6)


def test_gear_play_lets_a_wheel_lag_its_shaft_by_no_more_than_the_play(tmp_path: Path) -> None:
    script = """
machine = Machine(read_robot(sys.argv[2], {"motor.gear_play": 2.0}))
play = [machine.model.joint(f"{side} play").qposadr[0] for side in ("left", "right")]
seen = []
for step in range(400):
    share = 0.3 if step < 200 else -0.3
    machine.advance({"left": share, "right": -share}, SHORTED)
    seen.append(math.degrees(machine.data.qpos[play[0]]))
out(seen)
"""
    lag = ask(script, _robot(tmp_path))
    # Two degrees from side to side; the stops give a little under the motor's torque.
    assert min(lag) == pytest.approx(-1, abs=0.15) and max(lag) == pytest.approx(1, abs=0.15)


def test_a_mesh_is_drawn_and_neither_weighs_nor_touches_anything(tmp_path: Path) -> None:
    path = _robot(tmp_path, meshes=["below.stl"])
    (tmp_path / "below.stl").write_bytes(tetrahedron())
    script = """
machine = Machine(read_robot(sys.argv[2]), 0.05)
for _ in range(300):
    machine.advance(FREE, FREE)
out([machine.tilt(), float(machine.model.body_mass.sum()), int(machine.model.nmesh)])
"""
    drawn = ask(script, path)
    plain = ask(script, _robot(tmp_path / "plain"))
    assert drawn[:2] == plain[:2]
    assert (drawn[2], plain[2]) == (3, 2)


# ---- what is refused --------------------------------------------------------------------------

REFUSED = """
try:
    Machine(read_robot(sys.argv[2]))
except RobotError as error:
    out(str(error))
else:
    out(None)
"""


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"wheels__radius": {"value": 40, "unit": "mm"}}, "its source or say it is assumed"),
        ({"motor__gear_play": assumed(5, "deg", 0, 3)}, "outside its range"),
        ({"motor__friction": stated(1, "N*m")}, "motor.friction is not a field"),
        ({"contacts__hulls": {}}, "contacts.hulls"),
        ({"contacts__hulls": {"flat": stated([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], "mm")}},
         "is not a solid"),
        ({"imu__mounting": way("x up, z down", "x up, z left")}, "imu.mounting.options holds"),
        ({"imu__mounting": way("x north, z up", "x up, z left")}, "imu.mounting.options holds"),
        ({"own__sail": {"box": stated([1, 1, 1], "mm")}}, "sail, not in the parts list"),
        ({"parts__leave_out": ["mast"]}, "no mast to leave out"),
        ({"parts__file": "../parts.tsv"}, "beside the description"),
        ({"meshes": ["/etc/shape.stl"]}, "beside the description"),
        ({"parts_text": PARTS.replace("mass_kg", "mass_g")}, "has not the columns"),
        ({"parts_text": PARTS.replace("0.300", "heavy")}, "line 2 is not all numbers"),
        ({"parts_text": PARTS.replace("0.300", "0")}, "line 2 has no mass"),
        ({"parts_text": PARTS.replace("right wheel\t0.030", "right wheel\t0.040")},
         "do not weigh the same"),
        ({"parts_text": PARTS.replace("\t-80\t0\twheel", "\t80\t0\twheel")},
         "no wheel on one side"),
    ],
)  # fmt: skip
def test_a_robot_that_is_not_described_whole_is_refused(
    tmp_path: Path, changed: dict[str, Any], said: str
) -> None:
    answer = ask(REFUSED, _robot(tmp_path, **changed))
    assert answer is not None and said in answer


FACING = """
machine = Machine(read_robot(sys.argv[2]))
found = []
for turned in (0, 60, 90, 150, 180, 270):
    for lean in (-100, -30, 5, 80, 100):
        # First leaning about its own axle, then the whole robot turned about the upright.
        a, b = math.radians(turned) / 2, math.radians(lean) / 2
        machine.data.qpos[2] = 1.0
        machine.data.qpos[3:7] = [math.cos(a) * math.cos(b), -math.sin(a) * math.sin(b),
                                  math.cos(a) * math.sin(b), math.sin(a) * math.cos(b)]
        machine.settled()
        off = math.remainder(math.degrees(machine.heading()) - turned, 360)
        found.append([lean, math.degrees(machine.tilt()), off])
out(found)
"""


def test_a_robot_leans_as_much_whichever_way_it_faces_and_faces_the_same_however_it_leans(
    tmp_path: Path,
) -> None:
    for lean, tilt, off in ask(FACING, write_robot(tmp_path)[0]):
        assert tilt == pytest.approx(lean, abs=1e-6)
        assert off == pytest.approx(0, abs=1e-6)


HELD_TURNED = """
machine = Machine(read_robot(sys.argv[2]))
half = math.radians(float(sys.argv[3])) / 2
machine.data.qpos[3:7] = [math.cos(half), 0, 0, math.sin(half)]
machine.settled()
machine.hold(math.radians(10))
worst = 0
for _ in range(1500):
    machine.advance(FREE, FREE)
    worst = max(worst, abs(math.degrees(machine.tilt())))
out([math.degrees(machine.tilt()), worst])
"""


@pytest.mark.parametrize("turned", [0, 100, 180])
def test_a_hand_holds_a_robot_at_its_tilt_after_the_robot_has_turned_in_it(
    tmp_path: Path, turned: float
) -> None:
    """Past a quarter turn a hand that takes the room's front for the robot's throws it over."""
    ends, worst = ask(HELD_TURNED, write_robot(tmp_path)[0], str(turned))
    assert ends == pytest.approx(10, abs=0.5) and worst < 12


TILTED = """
from traces import Traces
robot = read_robot(sys.argv[2])
machine = Machine(robot)
limit = {"sensor_difference": {"value": 1, "unit": "deg", "source": "a test"}}
traces = Traces(robot, {"left": "a", "right": "b"}, limit)
row = {"gyro_dps": {"true": [0, 0, 0], "given": [0, 0, 0]},
       "accel_g": {"true": [0, 0, 1], "given": [0, 0, 1]}}
traces._sensor(1, row)
out([machine.imu_held()[0], traces.checks["mounting"].worst])
"""


@pytest.mark.parametrize("mounting", ["x forward, z up", "x back, z up"])
def test_a_sensor_board_with_its_front_edge_up_reads_a_robot_that_leans_back(
    tmp_path: Path, mounting: str
) -> None:
    where = _robot(
        tmp_path, imu__tilted=stated(2, "deg"), imu__mounting=way(mounting, "x left, z up")
    )
    accel, turned_round = ask(TILTED, where)
    ahead = accel[0] if mounting == "x forward, z up" else -accel[0]
    assert math.degrees(math.atan2(-ahead, accel[2])) == pytest.approx(-2)
    # A board a little off level is no board that sits the wrong way round.
    assert turned_round == pytest.approx(0 if mounting == "x forward, z up" else 180, abs=1e-4)
