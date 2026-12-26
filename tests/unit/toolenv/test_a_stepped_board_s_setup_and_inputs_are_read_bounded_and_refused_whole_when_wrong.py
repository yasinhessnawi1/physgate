"""A stepped run's setup and each line of its inputs are data, refused whole when wrong.

The setup says what is wired to which pin. A pin that is not on the board, or that serves two
parts, a misspelt field, or a line whose encoder jumps would otherwise pass as a robot nobody
drew.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from typing import Any

import pytest
from avrsim_node import evaluate

SETUP: dict[str, Any] = {
    "avrsim_step": 1,
    "board": "arduino_micro",
    "imu": {"device": "mpu6050", "scl": "PD0", "sda": "PD1"},
    "driver": {
        "device": "tb6612fng",
        "stby": "high",
        "channels": {
            "a": {"in1": "PD4", "in2": "PC6", "pwm": "PB5"},
            "b": {"in1": "PD7", "in2": "PD6", "pwm": "PB6"},
        },
    },
    "encoders": {"left": {"a": "PD2", "b": "PD3"}, "right": {"a": "PE6", "b": None}},
    "analog": {"pack": "PF6"},
}
LINE: dict[str, Any] = {
    "accel_g": [0, 0, 1],
    "gyro_dps": [0, 1.5, 0],
    "counts": {"left": 3, "right": -2},
    "analog_v": {"pack": 2.4},
}
READ = """
const { readSetup, readStep } = await import(`${SRC}/setup.js`);
const attempt = (read) => { try { return { ok: read() }; } catch (e) {
  return { refused: e.message, where: e.where ?? null, kind: e.constructor.name }; } };
"""


def _setup(setup: object) -> Any:
    text = setup if isinstance(setup, str) else json.dumps(setup)
    return evaluate(READ + f"out(attempt(() => readSetup({json.dumps(text)})));")


def _line(line: object) -> Any:
    text = line if isinstance(line, str) else json.dumps(line)
    return evaluate(
        READ + f"const setup = readSetup({json.dumps(json.dumps(SETUP))});"
        f"out(attempt(() => readStep({json.dumps(text)}, setup, {{ left: 0, right: 0 }})));"
    )


def test_a_right_setup_is_read_and_its_defaults_are_the_chip_s_own() -> None:
    found = _setup({**SETUP, "watch": [{"symbol": "count_left", "type": "int32"}], "sram_seed": 7})
    assert "ok" in found, found
    assert found["ok"]["watch"] == [{"symbol": "count_left", "type": "int32", "size": 4}]
    assert found["ok"]["chip"] == {"sram_seed": 7}
    assert found["ok"]["encoders"] == SETUP["encoders"]


def _put(*path: str) -> Callable[[dict[str, Any], object], None]:
    def put(setup: dict[str, Any], value: object) -> None:
        for name in path[:-1]:
            setup = setup[name]
        setup[path[-1]] = value

    return put


@pytest.mark.parametrize(
    ("path", "value", "where"),
    [
        (("avrsim_step",), 2, "setup.avrsim_step"),
        (("board",), "balboa32u4", "setup.board"),
        (("imu", "device"), "lsm6ds33", "setup.imu.device"),
        (("imu", "scl"), "PD5", "setup.imu.scl"),
        (("imu", "filter"), "three poles", "setup.imu.filter"),
        (("driver", "device"), "drv8838", "setup.driver.device"),
        (("driver", "stby"), "on", "setup.driver.stby"),
        (("driver", "channels", "b", "pwm"), "PB5", "setup.driver.channels.b.pwm"),
        (("encoders", "left", "b"), "PD2", "setup.encoders.left.b"),
        (("encoders", "Left"), {"a": None, "b": None}, "setup.encoders"),
        (("analog", "pack"), "PB4", "setup.analog.pack"),
        (("analog", "pack"), None, "setup.analog.pack"),
        (("pull_ups",), True, "setup.pull_ups"),
        (("watch",), [{"symbol": "x", "type": "float"}], "setup.watch[0].type"),
        (("watch",), [{"symbol": "x y", "type": "int8"}], "setup.watch[0].symbol"),
        (("watch",), [{"symbol": "x", "type": "int8"}] * 2, "setup.watch[1].symbol"),
        (("watch",), [{"symbol": "x", "type": "int8"}] * 33, "setup.watch"),
    ],
)
def test_a_wrong_setup_is_refused_where_it_is_wrong(
    path: tuple[str, ...], value: object, where: str
) -> None:
    setup = copy.deepcopy(SETUP)
    _put(*path)(setup, value)
    found = _setup(setup)
    assert found.get("where") == where, found
    assert found["kind"] == "ScenarioError"


@pytest.mark.parametrize("name", sorted(SETUP))
def test_a_setup_without_one_of_its_parts_is_refused(name: str) -> None:
    found = _setup({key: value for key, value in SETUP.items() if key != name})
    assert found.get("where") == f"setup.{name}", found


def test_a_right_line_is_read() -> None:
    found = _line(LINE)
    assert found == {
        "ok": {
            "accel": [0, 0, 1],
            "gyro": [0, 1.5, 0],
            "counts": {"left": 3, "right": -2},
            "analog": {"pack": 2.4},
        }
    }


@pytest.mark.parametrize(
    ("changed", "where"),
    [
        ({"accel_g": [0, 0]}, "step.accel_g"),
        ({"accel_g": [0, 0, "1"]}, "step.accel_g[2]"),
        ({"gyro_dps": [0, 1e9, 0]}, "step.gyro_dps[1]"),
        ({"counts": {"left": 3}}, "step.counts.right"),
        ({"counts": {"left": 3.5, "right": 0}}, "step.counts.left"),
        ({"counts": {"left": 201, "right": 0}}, "step.counts.left"),
        ({"analog_v": {"pack": 6}}, "step.analog_v.pack"),
        ({"analog_v": {"pack": 1, "light": 1}}, "step.analog_v.light"),
        ({"t": 1}, "step.t"),
    ],
)
def test_a_wrong_line_is_refused_where_it_is_wrong(changed: dict[str, Any], where: str) -> None:
    assert _line({**LINE, **changed}).get("where") == where


@pytest.mark.parametrize("text", ["", "{", "[]", "null", "1"])
def test_a_line_or_setup_that_is_no_object_is_refused(text: str) -> None:
    assert _line(text).get("where") == "step"
    assert _setup(text).get("where") == "setup"
