"""The simulated robot is wired as its drawing says: pins, lead colours, divider.

The simulator is told where every signal goes from the electrical design's netlist alone, so a
firmware that has a pin elsewhere, or a drawing with two leads exchanged, shows as the fault it
would be on the bench. The helper is standard library only and is loaded here as it is.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from robot_fixture import NETS, ROBOT, VALUES, netlist, swapped, way, write_robot

ROBOTSIM = Path(__file__).resolve().parents[3] / "toolenv" / "robotsim"
MOTORS = {"M1": "left", "M2": "right"}


def _module(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROBOTSIM / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def quantities() -> ModuleType:
    return _module("quantities")


@pytest.fixture(scope="module")
def wiring(quantities: ModuleType) -> ModuleType:
    return _module("wiring")


def _read(wiring: ModuleType, where: Path, **changed: Any) -> dict[str, Any]:
    path = where / "wiring.net"
    text = netlist(changed.get("nets", NETS), changed.get("values", VALUES))
    path.write_text(text, encoding="utf-8")
    found = wiring.read_wiring(str(path), changed.get("motors", MOTORS))
    assert isinstance(found, dict)
    return found


def test_every_signal_is_on_the_pin_the_drawing_gives_it(
    wiring: ModuleType, tmp_path: Path
) -> None:
    found = _read(wiring, tmp_path)
    assert found["setup"] == {
        "imu": {"device": "mpu6050", "scl": "PD0", "sda": "PD1"},
        "driver": {
            "device": "tb6612fng",
            "stby": "high",
            "channels": {
                "a": {"in1": "PD4", "in2": "PC6", "pwm": "PB5"},
                "b": {"in1": "PD7", "in2": "PD6", "pwm": "PB6"},
            },
        },
        "encoders": {"left": {"a": "PD2", "b": "PD3"}, "right": {"a": "PE6", "b": "PB7"}},
    }
    assert found["polarity"] == {"left": 1, "right": 1}
    assert found["channel"] == {"left": "a", "right": "b"}
    assert found["pack_share"] == pytest.approx(1 / 3)
    assert found["analog_nets"] == {"pack": "PF7", "/LIGHT": "PF6"}


def test_exchanging_an_encoder_s_two_leads_exchanges_its_channels(
    wiring: ModuleType, tmp_path: Path
) -> None:
    found = _read(wiring, tmp_path, nets=swapped("/L_A", "/L_B"))
    assert found["setup"]["encoders"]["left"] == {"a": "PD3", "b": "PD2"}
    assert found["setup"]["encoders"]["right"] == {"a": "PE6", "b": "PB7"}


def test_exchanging_a_motor_s_leads_turns_its_polarity_and_motors_can_change_channel(
    wiring: ModuleType, tmp_path: Path
) -> None:
    found = _read(wiring, tmp_path, nets=swapped("/R_RED", "/R_BLACK"))
    assert found["polarity"] == {"left": 1, "right": -1}
    found = _read(wiring, tmp_path, motors={"M1": "right", "M2": "left"})
    assert found["channel"] == {"left": "b", "right": "a"}
    assert found["setup"]["encoders"]["right"] == {"a": "PD2", "b": "PD3"}


def test_a_wire_left_off_the_drawing_is_left_off_the_board(
    wiring: ModuleType, tmp_path: Path
) -> None:
    nets = copy.deepcopy(NETS)
    nets["/R_B"] = [node for node in nets["/R_B"] if node[0] == "M2"]
    nets["/PWMA"] = [node for node in nets["/PWMA"] if node[0] == "U1"]
    found = _read(wiring, tmp_path, nets=nets)["setup"]
    assert found["encoders"]["right"] == {"a": "PE6", "b": None}
    assert found["driver"]["channels"]["a"]["pwm"] is None


def _nets(**changed: list[tuple[str, str, str]]) -> dict[str, list[tuple[str, str, str]]]:
    return {**NETS, **{f"/{name}": nodes for name, nodes in changed.items()}}


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        # The header's name and the port written beside it are two witnesses of one pin.
        (
            {"nets": _nets(L_A=[("M1", "5", "A_yellow_5"), ("U1", "4", "D0/RX_(PD4)_4")])},
            "disagree",
        ),
        ({"nets": _nets(L_A=[("M1", "5", "B_yellow_5"), ("U1", "4", "D0_4")])}, "yellow lead B"),
        ({"nets": _nets(L_RED=[("M1", "1", "M1_1"), ("U2", "AO1", "AO1")])}, "no red lead"),
        ({"nets": _nets(L_RED=[("M1", "1", "red_1"), ("U2", "BO1", "BO1")])}, "BO1"),
        ({"nets": _nets(L_BLACK=[("M1", "2", "black_2")])}, "each drive one motor"),
        ({"nets": {**NETS, "+5V": [*NETS["+5V"], ("U3", "9", "AD0")]}}, "AD0"),
        ({"values": {**VALUES, "U3": "gyro"}}, "0 parts called MPU-6050"),
        ({"values": {**VALUES, "Q1": "Arduino Micro"}}, "2 parts called Arduino Micro"),
        ({"values": {**VALUES, "R1": "as fitted"}}, "resistor value"),
        ({"motors": {"M1": "left", "M9": "right"}}, "no motor M9"),
        ({"motors": {"M1": "left", "M2": "left"}}, "one on the left and one on the right"),
    ],
)
def test_a_drawing_that_cannot_be_read_one_way_is_refused(
    wiring: ModuleType, quantities: ModuleType, tmp_path: Path, changed: Any, said: str
) -> None:
    with pytest.raises(quantities.RobotError, match=said):
        _read(wiring, tmp_path, **changed)


@pytest.mark.parametrize("text", ["", "(export", "(export))", "(netlist (nets))", "(" * 100, "x"])
def test_a_file_that_is_no_netlist_is_refused(
    wiring: ModuleType, quantities: ModuleType, tmp_path: Path, text: str
) -> None:
    path = tmp_path / "wiring.net"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(quantities.RobotError, match="netlist"):
        wiring.read_wiring(str(path), MOTORS)


# ---- a value is stated or assumed, and an assumed one can be swept ----------------------------


def test_an_assumed_number_is_listed_with_its_range_and_can_be_moved_within_it(
    quantities: ModuleType,
) -> None:
    given = {"value": 1, "unit": "deg", "assumed": True, "range": [0, 3], "why": "nobody says"}
    reader = quantities.Reader({"motor.gear_play": 2.0})
    found = reader.number(given, "motor.gear_play", "angle")
    assert found == pytest.approx(0.0349066, rel=1e-5)
    assert reader.assumed == [
        {"what": "motor.gear_play", "value": 2.0, "unit": "deg", "range": [0, 3],
         "why": "nobody says"}
    ]  # fmt: skip
    reader.finish()
    with pytest.raises(quantities.RobotError, match="outside its range"):
        quantities.Reader({"x": 4.0}).number(given, "x", "angle")


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"value": 1, "unit": "mm"}, "its source or say it is assumed"),
        ({"value": 1, "unit": "mm", "source": "a", "assumed": True}, "one of the two"),
        ({"value": 1, "unit": "mm", "source": " "}, "source is empty"),
        ({"value": 1, "unit": "mm", "assumed": True, "why": "b"}, "no range"),
        ({"value": 1, "unit": "mm", "assumed": True, "range": [0, 2]}, "does not say why"),
        ({"value": 1, "unit": "mm", "assumed": False, "range": [0, 2], "why": "b"}, "not true"),
        ({"value": 1, "unit": "kg", "source": "a"}, "not a unit of length"),
        ({"value": True, "unit": "mm", "source": "a"}, "not a number"),
        ({"value": -1, "unit": "mm", "source": "a"}, "out of bounds"),
        ({"value": 1, "source": "a"}, "unit is missing"),
        (1, "not an object"),
    ],
)
def test_a_number_without_a_unit_or_an_origin_is_refused(
    quantities: ModuleType, given: object, said: str
) -> None:
    with pytest.raises(quantities.RobotError, match=said):
        quantities.Reader().number(given, "wheels.radius", "length")


TURNS = ("clockwise", "counterclockwise")


def test_an_assumed_way_is_listed_with_its_settings_and_can_be_set_to_another(
    quantities: ModuleType,
) -> None:
    given = way("clockwise", "counterclockwise")
    reader = quantities.Reader({"motor.turns": "counterclockwise"})
    assert reader.choice(given, "motor.turns", TURNS) == "counterclockwise"
    assert reader.assumed == [
        {"what": "motor.turns", "value": "counterclockwise", "options": list(TURNS),
         "why": "a test"}
    ]  # fmt: skip
    reader.finish()


@pytest.mark.parametrize(
    ("given", "override", "said"),
    [
        ({"value": "clockwise", "assumed": True, "why": "a"}, None, "no options to run"),
        (way("clockwise"), None, "two settings at least"),
        (way("clockwise", "clockwise"), None, "two settings at least"),
        (way("clockwise", "sideways"), None, "options holds sideways"),
        ({**way("clockwise", "counterclockwise"), "value": "still"}, None, "is not one of"),
        ({**way("clockwise", "counterclockwise"), "options": 2}, None, "no options to run"),
        ({"value": "clockwise", "source": "a", "options": list(TURNS)}, None, "belongs to an"),
        (way("clockwise", "counterclockwise"), "still", "is still, not one of its options"),
        (way("clockwise", "counterclockwise"), 1.0, "is 1.0, not one of its options"),
        ({"value": "clockwise", "source": "a"}, "counterclockwise", "stated by the design"),
    ],
)
def test_an_assumed_way_without_settings_to_run_is_refused(
    quantities: ModuleType, given: object, override: object, said: str
) -> None:
    reader = quantities.Reader({} if override is None else {"motor.turns": override})
    with pytest.raises(quantities.RobotError, match=said):
        reader.choice(given, "motor.turns", TURNS)


def test_an_assumed_list_is_refused_for_it_cannot_be_swept(quantities: ModuleType) -> None:
    given = {"value": [1, 2, 3], "unit": "mm", "assumed": True, "why": "a"}
    with pytest.raises(quantities.RobotError, match="a list cannot be swept"):
        quantities.Reader().numbers(given, "imu.place", "length", (3,))


def test_a_stated_number_is_not_swept_and_a_sweep_of_nothing_is_refused(
    quantities: ModuleType,
) -> None:
    reader = quantities.Reader({"battery.voltage": 9.0})
    with pytest.raises(quantities.RobotError, match="stated by the design"):
        reader.number(ROBOT["battery"]["voltage"], "battery.voltage", "voltage")
    with pytest.raises(quantities.RobotError, match="nothing assumed is called battery.voltage"):
        reader.finish()


def test_a_name_given_twice_in_a_description_is_refused(
    quantities: ModuleType, tmp_path: Path
) -> None:
    description, _ = write_robot(tmp_path)
    assert quantities.read_json(str(description), "description") == json.loads(json.dumps(ROBOT))
    description.write_text('{"a": 1, "a": 2}', encoding="utf-8")
    with pytest.raises(quantities.RobotError, match="twice"):
        quantities.read_json(str(description), "description")
