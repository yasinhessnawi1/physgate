"""The whole loop: a sketch compiled here balances the simulated robot, or its wiring stops it.

The firmware runs instruction by instruction on the simulated board; the robot's body and
motors move in MuJoCo; the netlist says which wire goes where. The same firmware on a drawing
with one encoder's two leads exchanged is the check that the wiring is the drawing's.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from avr_program import RETI, elf, program, store
from avrsim_rig import build, environment
from robot_fixture import NETS, ROBOT, SKETCH, said, swapped, tetrahedron, write_robot
from robotsim_rig import ask, loop

pytestmark = pytest.mark.integration

#: Let go two degrees forward, then pushed: long enough to settle after each.
RUN = ("--seconds", "3.2", "--tilt-deg", "2", "--push", "1.5,0.8")
WATCH = ("--watch", "count_left:int32", "--watch", "count_right:int32", "--watch",
         "pack_raw:uint16")  # fmt: skip


@pytest.fixture(scope="module")
def sketch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(environment(), tmp_path_factory.mktemp("sketch"), SKETCH, "micro")


def _run(
    where: Path, elf: Path, *more: str, nets: Any = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    description, drawing = write_robot(where, nets=nets)
    trace = where / "run.jsonl"
    done = loop("--robot", description, "--netlist", drawing, "--elf", elf, "--trace", trace,
                *RUN, *WATCH, *more)  # fmt: skip
    assert done.returncode == 0, done.stderr
    header, *rows = (json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines())
    assert header["type"] == "header" and header["label"] == "simulated"
    return json.loads(done.stdout), rows


@pytest.fixture(scope="module")
def standing(
    sketch: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return _run(tmp_path_factory.mktemp("standing"), sketch)


def test_the_robot_stands_on_its_firmware_and_takes_a_push(
    standing: tuple[dict[str, Any], list[dict[str, Any]]],
) -> None:
    found, rows = standing
    measured = found["measured"]
    assert measured["outcome"]["value"] == "stood"
    assert measured["body_first_touched_the_floor"] is None
    assert len(rows) == 3200 and measured["simulated_time"] == {"value": 3.2, "unit": "s"}
    low, high = measured["tilt_in_the_last_second"]["value"]
    assert -5 < low < high < 5
    # The push was given: the tilt rate jumps by it, in deg/s, within a few milliseconds.
    let_go = next(i for i, row in enumerate(rows) if row["released"])
    before, after = rows[let_go + 1499]["tilt_rate"], rows[let_go + 1503]["tilt_rate"]
    assert after - before == pytest.approx(45.8, abs=5)


def test_it_is_held_at_its_tilt_until_the_firmware_takes_hold_of_a_motor(
    standing: tuple[dict[str, Any], list[dict[str, Any]]],
) -> None:
    # The driver's standby is tied high in the drawing, so being awake says nothing.
    found, rows = standing
    let_go = next(i for i, row in enumerate(rows) if row["released"])
    assert found["measured"]["let_go_after_power_on"]["value"] == let_go / 1000
    assert let_go > 100, "the sketch waits a tenth of a second before it drives"
    assert {row["tilt"] for row in rows[:let_go]} == {rows[0]["tilt"]}
    assert rows[0]["tilt"] == pytest.approx(2)
    assert all(row["driver"]["a"]["standby"] == 0 for row in rows)


def test_the_firmware_reads_the_encoders_and_the_pack_it_is_wired_to(
    standing: tuple[dict[str, Any], list[dict[str, Any]]],
) -> None:
    _, rows = standing
    said, true = rows[-1]["firmware_says"], rows[-1]["counts"]
    assert max(abs(row["counts"]["left"]) for row in rows) > 20
    # The counts of the last millisecond are given to the chip in the next one.
    assert said["count_left"] == pytest.approx(true["left"], abs=5)
    assert said["count_right"] == pytest.approx(true["right"], abs=5)
    # 7.4 V less the sag of 0.1 A in 0.1 ohm, a third of it, on a 5 V converter of 1024 steps.
    assert said["pack_raw"] == pytest.approx(7.39 / 3 / 5 * 1024, abs=2)


def test_with_the_encoders_leads_exchanged_the_firmware_counts_backwards_and_it_falls(
    sketch: Path, tmp_path: Path
) -> None:
    nets = swapped("/L_A", "/L_B")
    nets["/R_A"], nets["/R_B"] = swapped("/R_A", "/R_B")["/R_A"], swapped("/R_A", "/R_B")["/R_B"]
    found, rows = _run(tmp_path, sketch, nets=nets)
    fell = found["measured"]["body_first_touched_the_floor"]
    assert fell is not None and fell["shapes"]
    assert found["measured"]["outcome"]["value"] == "fell"
    let_go = next(i for i, row in enumerate(rows) if row["released"])
    upright = rows[let_go + round(fell["value"] * 1000) - 1]
    assert abs(upright["counts"]["left"]) > 50
    assert upright["firmware_says"]["count_left"] == pytest.approx(
        -upright["counts"]["left"], abs=10
    )


@pytest.mark.parametrize(
    ("setting", "stands"),
    [
        ("motor.red_positive_turns=clockwise", False),
        ("motor.a_leads_b_turning=clockwise", False),
        ("imu.mounting=x back, z up", False),
    ],
)
def test_the_way_a_part_turns_or_sits_can_be_set_from_outside_and_decides_the_run(
    sketch: Path, tmp_path: Path, setting: str, stands: bool
) -> None:
    description, drawing = write_robot(tmp_path)
    done = loop("--robot", description, "--netlist", drawing, "--elf", sketch, "--seconds", "2.5",
                "--tilt-deg", "1", "--assume", setting)  # fmt: skip
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert (found["measured"]["outcome"]["value"] == "stood") is stands
    name, value = setting.split("=")
    entry = next(entry for entry in found["assumed"] if entry["what"] == name)
    assert entry["value"] == value and value in entry["options"]


def test_the_same_run_twice_gives_the_same_trace(
    standing: tuple[dict[str, Any], list[dict[str, Any]]], sketch: Path, tmp_path: Path
) -> None:
    _, rows = _run(tmp_path, sketch)
    assert rows == standing[1]


def test_a_firmware_that_wakes_its_driver_and_commands_nothing_does_not_hold_the_robot_up(
    tmp_path: Path,
) -> None:
    # Held dead level, a firmware at rest has nothing to correct: waiting for it to act would
    # keep the robot in the hand for good, and read as a robot that stands.
    wakes = tmp_path / "wakes.elf"
    wakes.write_bytes(elf(program([*store(0x30, 0x20), *store(0x31, 0x20)], [], RETI), {}))
    nets = copy.deepcopy(NETS)
    nets["+5V"] = [node for node in nets["+5V"] if node[1] != "STBY"]
    nets["/STBY"] = [("U1", "20", "A2_(D20_PF5_ADC5)_20"), ("U2", "STBY", "STBY_STBY")]
    found = _measure(tmp_path / "wired", wakes, nets)
    # The board's 66 ms start, then a tenth of a second awake.
    assert found["let_go_after_power_on"] is not None, "the robot was never let go"
    assert found["let_go_after_power_on"]["value"] == pytest.approx(0.166, abs=0.003)
    # On a drawing that ties the driver awake, awake says nothing: this firmware never acts.
    found = _measure(tmp_path / "tied", wakes, None)
    assert found["let_go_after_power_on"] is found["largest_tilt"] is found["travelled"] is None
    assert "never drove or held a motor" in found["outcome"]["reason"]


def _measure(where: Path, image: Path, nets: Any) -> dict[str, Any]:
    robot = copy.deepcopy(ROBOT)
    robot["firmware"] = {"self_check": said("none")}
    description, drawing = write_robot(where, robot, nets)
    done = loop("--robot", description, "--netlist", drawing, "--elf", image, "--seconds", "0.4")
    assert done.returncode == 3, done.stderr
    measured = json.loads(done.stdout)["measured"]
    assert isinstance(measured, dict) and measured["outcome"]["value"] == "not decided"
    return measured


def _loose_numbers(found: object) -> list[object]:
    """Every number in ``found`` that no unit belongs to."""
    if isinstance(found, dict):
        if "unit" in found:
            return []
        return [n for inner in found.values() for n in _loose_numbers(inner)]
    if isinstance(found, list):
        return [n for inner in found for n in _loose_numbers(inner)]
    return [found] if type(found) in (int, float) else []


def test_the_answer_is_labelled_and_lists_what_it_assumed(
    standing: tuple[dict[str, Any], list[dict[str, Any]]],
) -> None:
    found, _ = standing
    assert set(found) == {"label", "robot", "mujoco", "robot_files", "robot_sha256",
                          "netlist_sha256", "elf_sha256", "simulation_sha256",
                          "simulation_files", "measured", "assumed", "not_shown"}  # fmt: skip
    assert found["label"] == "simulated" and found["mujoco"] == "3.17.0"
    names = {entry["what"] for entry in found["assumed"]}
    assert {
        "motor.gear_play",
        "battery.resistance",
        "motor.red_positive_turns",
        "imu.mounting",
    } <= names
    assert any("bench check" in line for line in found["not_shown"])
    measured = dict(found["measured"])
    board = measured.pop("board")
    assert _loose_numbers(measured) == []
    assert board["rig"]["board"] == "arduino_micro" and board["end"]["unmodelled"] == {}


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        (("--assume", "motor.gear_play=9"), "outside its range"),
        (("--assume", "motor.resistance=5"), "stated by the design"),
        (("--assume", "motor.red_positive_turns=sideways"), "is sideways, not one of its options"),
        (("--assume", "motor.gear_play=much"), "motor.gear_play is much, not a number"),
        (("--watch", "nothing:int8"), "nothing is not a variable in the ELF"),
        (("--seconds", "0"), "a run lasts more than 0"),
        (("--push", "3.2,1"), "falls after the end"),
        (("--spin", "3.15,1"), "falls after the end: the run lasts 3.2 s and it was let go at"),
    ],
)
def test_a_run_that_cannot_be_made_is_refused_in_a_line(
    sketch: Path, tmp_path: Path, changed: tuple[str, ...], said: str
) -> None:
    description, drawing = write_robot(tmp_path)
    done = loop("--robot", description, "--netlist", drawing, "--elf", sketch, *RUN, *changed)
    assert (done.returncode, done.stdout) == (2, "")
    assert said in done.stderr and "Traceback" not in done.stderr


def test_the_answer_holds_what_was_asked_and_the_bytes_it_rests_on(
    sketch: Path, tmp_path: Path
) -> None:
    asked = ("--seconds", "0.5", "--tilt-deg", "-3", "--spin", "0.1,-0.4", "--assume",
             "motor.gear_play=1.5")  # fmt: skip

    def answer(where: Path, change: Any = None) -> dict[str, Any]:
        robot = copy.deepcopy(ROBOT)
        robot["meshes"] = ["shape.stl"]
        description, drawing = write_robot(where, robot)
        (where / "shape.stl").write_bytes(tetrahedron())
        if change is not None:
            change(where)
        done = loop("--robot", description, "--netlist", drawing, "--elf", sketch, *asked)
        assert done.returncode == 3, done.stderr
        found = json.loads(done.stdout)
        assert isinstance(found, dict)
        return found

    first = answer(tmp_path / "a")
    assert first["measured"]["asked"] == {
        "seconds": {"value": 0.5, "unit": "s"},
        "lifted": None,
        "tilt": {"value": pytest.approx(-3), "unit": "deg"},
        "pushes": [
            {
                "after_let_go": {"value": 0.1, "unit": "s"},
                "tilt_rate": {"value": -0.4, "unit": "rad/s"},
                "moves": "the tilt alone",
                "given": True,
            }
        ],
        "pack": [],
        "laid_down": None,
        "broken_on_purpose": [],
        "modelled": {"filter_shape": "one pole", "hand": {"value": 1.0, "unit": "1"}},
        "stopped_after_a_fall": None,
    }
    assumed = {entry["what"]: entry for entry in first["assumed"]}
    assert assumed["motor.gear_play"]["value"] == 1.5
    assert set(first["robot_files"]) == {"robot.json", "parts.tsv", "shape.stl"}
    assert first["elf_sha256"] == hashlib.sha256(sketch.read_bytes()).hexdigest()

    def parts(where: Path) -> None:
        text = (where / "parts.tsv").read_text(encoding="utf-8")
        (where / "parts.tsv").write_text(text.replace("0.120", "0.121"), encoding="utf-8")

    def mesh(where: Path) -> None:
        (where / "shape.stl").write_bytes(tetrahedron(91))

    for name, change in (("parts", parts), ("mesh", mesh)):
        other = answer(tmp_path / name, change)
        assert other["robot_sha256"] != first["robot_sha256"], name
        assert other["netlist_sha256"] == first["netlist_sha256"]


def test_the_simulation_s_hash_covers_every_file_a_run_uses(tmp_path: Path) -> None:
    script = """
import os
import loop
loop.AVRSIM = os.path.join(sys.argv[2], "bin", "avrsim")
first = loop.simulation_files()
with open(os.path.join(sys.argv[2], "src", "mpu6050.js"), "a") as file:
    file.write("// changed\\n")
second = loop.simulation_files()
out([first, [name for name in first if first[name] != second[name]]])
"""
    board = tmp_path / "avrsim"
    shutil.copytree(environment() / "avrsim", board)
    subprocess.run(["chmod", "-R", "u+w", str(board)], check=True)
    files, changed = ask(script, board)
    assert changed == ["avrsim/src/mpu6050.js"]
    held = {f"avrsim/{path.relative_to(board)}" for path in board.rglob("*") if path.is_file()}
    held |= {f"robotsim/{path.name}" for path in (environment() / "robotsim").glob("*.py")}
    assert set(files) == held
    assert {"robotsim/loop.py", "avrsim/src/tb6612fng.js", "avrsim/package-lock.json"} <= held
    assert any(name.startswith("avrsim/node_modules/avr8js/") for name in held)


def test_an_analog_wire_nobody_gives_a_voltage_is_refused(sketch: Path, tmp_path: Path) -> None:
    robot = copy.deepcopy(ROBOT)
    del robot["analog"]
    description, drawing = write_robot(tmp_path, robot, NETS)
    done = loop("--robot", description, "--netlist", drawing, "--elf", sketch, *RUN)
    assert done.returncode == 2 and "/LIGHT no voltage" in done.stderr
