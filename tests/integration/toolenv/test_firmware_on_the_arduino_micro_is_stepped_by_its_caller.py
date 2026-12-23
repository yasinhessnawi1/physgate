"""Compiled firmware on the simulated Arduino Micro, stepped a millisecond at a time.

The board is wired by a setup and moved by whoever steps it: a line of inputs in, a millisecond
of the chip, a line of what the motor driver's pins did. Small programs in machine code pin
the chip's side of it; a sketch built here reads the sensors back.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from avr_program import RETI, elf, program, store, wait_clear, wait_set
from avrsim_rig import EMPTY, avrsim, build, environment

pytestmark = pytest.mark.integration

SETUP: dict[str, Any] = {
    "avrsim_step": 1,
    "board": "arduino_micro",
    "imu": {"device": "mpu6050", "scl": "PD0", "sda": "PD1"},
    "driver": {
        "device": "tb6612fng",
        "stby": "PF5",
        "channels": {
            "a": {"in1": "PD4", "in2": "PC6", "pwm": "PB5"},
            "b": {"in1": "PD7", "in2": "PD6", "pwm": "PB6"},
        },
    },
    "encoders": {"left": {"a": "PD2", "b": "PD3"}, "right": {"a": "PE6", "b": "PB4"}},
    "analog": {"pack": "PF6", "light": "PF7"},
}
#: The Micro's start-up: the crystal's 16K + 14 cycles and 65 ms, then the sketch.
START_MS = 67


def _inputs(left: int = 0, right: int = 0, **more: Any) -> dict[str, Any]:
    return {
        "accel_g": [0, 0, 1],
        "gyro_dps": [0, 0, 0],
        "counts": {"left": left, "right": right},
        "analog_v": {"pack": 2.5, "light": 1.25},
        **more,
    }


def _raw(image: Path, setup: dict[str, Any], text: str) -> subprocess.CompletedProcess[str]:
    path = image.parent / "setup.json"
    path.write_text(json.dumps(setup), encoding="utf-8")
    return subprocess.run(
        [str(avrsim(environment())), "step", "--elf", str(image), "--setup", str(path)],
        input=text, cwd="/", env=EMPTY, capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip


def _step(
    image: Path, lines: list[dict[str, Any]], setup: dict[str, Any] | None = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    done = _raw(image, setup or SETUP, "".join(json.dumps(line) + "\n" for line in lines))
    assert done.returncode == 0, done.stderr
    header, *steps, end = (json.loads(line) for line in done.stdout.splitlines())
    assert header["type"] == "header" and header["rig"]["board"] == "arduino_micro"
    assert end["type"] == "end" and end["steps"] == len(steps)
    assert [step["step"] for step in steps] == list(range(1, len(steps) + 1))
    return steps, end


def _image(where: Path, setup: list[int], loop: list[int] | None = None) -> Path:
    path = where / "program.elf"
    path.write_bytes(elf(program(setup, loop or [], RETI), {"mark": (0x200, 1)}))
    return path


PORTB, PORTC, PORTD, PORTF = 0x25, 0x28, 0x2B, 0x31
#: Both PWM channels at 20 kHz, a quarter and three quarters high.
PWM = [
    *store(PORTB - 1, 0x60),
    *store(0x87, 0x01), *store(0x86, 0x90),
    *store(0x89, 0x00), *store(0x88, 0x64),
    *store(0x8B, 0x01), *store(0x8A, 0x2C),
    *store(0x80, 0xA2), *store(0x81, 0x11),
]  # fmt: skip
OUTPUTS = [*store(PORTC - 1, 0x40), *store(PORTD - 1, 0xD0), *store(PORTF - 1, 0x20)]


def test_the_driver_s_shares_are_measured_at_its_pins(tmp_path: Path) -> None:
    # Channel A forward at a quarter, channel B reversed at three quarters, the driver awake.
    image = _image(
        tmp_path,
        [*PWM, *OUTPUTS, *store(PORTD, 0x10 | 0x40), *store(PORTF, 0x20)],
    )
    steps, end = _step(image, [_inputs()] * (START_MS + 5))
    for step in steps[: START_MS - 2]:
        assert step["driver"]["a"]["standby"] == step["driver"]["b"]["standby"] == 1
    driver = steps[-1]["driver"]
    assert driver["a"]["forward"] == pytest.approx(0.25, abs=0.002)
    assert driver["a"]["brake"] == pytest.approx(0.75, abs=0.002)
    assert driver["b"]["reverse"] == pytest.approx(0.75, abs=0.002)
    assert driver["b"]["brake"] == pytest.approx(0.25, abs=0.002)
    assert end["resets"][0]["mcusr_at_sketch_start"] == 0
    assert round(end["resets"][0]["sketch_start_cycle"] / 16_000) in (START_MS - 1, START_MS)


def test_the_wiring_and_not_the_firmware_says_what_a_pin_does(tmp_path: Path) -> None:
    image = _image(
        tmp_path,
        [*PWM, *OUTPUTS, *store(PORTD, 0x10 | 0x40), *store(PORTF, 0x20)],
    )
    setup = copy.deepcopy(SETUP)
    a, b = setup["driver"]["channels"]["a"], setup["driver"]["channels"]["b"]
    a["in1"], a["in2"] = a["in2"], a["in1"]
    b["pwm"] = None  # the wire left off: the driver's own pull-down holds it low
    driver = _step(image, [_inputs()] * (START_MS + 5), setup)[0][-1]["driver"]
    assert driver["a"]["forward"] == 0
    assert driver["a"]["reverse"] == pytest.approx(0.25, abs=0.002)
    assert driver["b"]["brake"] == 1


def test_both_inputs_low_leaves_the_motor_free_and_marks_the_state_the_table_omits(
    tmp_path: Path,
) -> None:
    image = _image(tmp_path, [*OUTPUTS, *store(PORTF, 0x20)])
    driver = _step(image, [_inputs()] * (START_MS + 5))[0][-1]["driver"]
    assert driver["a"] == {
        "forward": 0, "reverse": 0, "brake": 0, "off": 1, "standby": 0, "unlisted": 1,
    }  # fmt: skip


def test_a_watched_variable_is_read_from_the_chip_s_memory(tmp_path: Path) -> None:
    setup = {**SETUP, "watch": [{"symbol": "mark", "type": "int8"}]}
    steps, _ = _step(_image(tmp_path, store(0x200, 0x9C)), [_inputs()] * (START_MS + 2), setup)
    assert steps[-1]["watch"] == {"mark": -100}
    for item, said in (
        ({"symbol": "other", "type": "int8"}, "other is not a variable"),
        ({"symbol": "mark", "type": "int16"}, "mark is 1 bytes in the ELF, not int16"),
    ):
        done = _raw(tmp_path / "program.elf", {**SETUP, "watch": [item]}, "")
        assert done.returncode == 2 and said in done.stderr, done.stderr


def test_a_watchdog_reset_starts_the_sketch_again_and_is_counted(tmp_path: Path) -> None:
    # The watchdog's timed sequence: 16 ms, reset; the program never feeds it.
    image = _image(tmp_path, [*store(0x60, 0x18), *store(0x60, 0x08)])
    steps, end = _step(image, [_inputs()] * 250)
    assert [reset["cause"] for reset in end["resets"]][:3] == ["power_on", "watchdog", "watchdog"]
    assert steps[-1]["resets"] == len(end["resets"]) - 1 >= 2
    # The bootloader clears the flag, so the sketch cannot see which reset it was.
    assert {reset["mcusr_at_sketch_start"] for reset in end["resets"][:3]} == {0}


def test_what_the_board_cannot_stand_behind_ends_the_run_and_says_why(tmp_path: Path) -> None:
    # A conversion of ADC4, where the setup wires nothing.
    image = _image(tmp_path, [*store(0x7C, 0x44), *store(0x7A, 0xC7)])
    steps, end = _step(image, [_inputs()] * (START_MS + 20))
    assert len(steps) < START_MS + 3
    assert steps[-1]["evidence_end"]["cause"] == "adc_input"
    assert end["evidence_end"] == steps[-1]["evidence_end"]
    assert all(step["evidence_end"] is None for step in steps[:-1])


def test_the_inertial_sensor_answers_only_on_the_chip_s_own_bus_pins(tmp_path: Path) -> None:
    # START, then its address to write: TWSR's status is 0x18 for an ACK and 0x20 without.
    twcr = 0xBC
    ask = [
        *store(0xB8, 12), *store(twcr, 0xA4), *wait_set(twcr, 7), *store(0xBB, 0xD0),
        *store(twcr, 0x84), *wait_set(twcr, 7), *store(twcr, 0x94), *wait_clear(twcr, 4),
    ]  # fmt: skip
    image = _image(tmp_path, ask)
    _, end = _step(image, [_inputs()] * (START_MS + 3))
    assert (end["twi"]["addresses"], end["twi"]["nacks"]) == (1, 0)
    setup = copy.deepcopy(SETUP)
    setup["imu"]["scl"], setup["imu"]["sda"] = "PD1", "PD0"
    _, end = _step(image, [_inputs()] * (START_MS + 3), setup)
    assert (end["twi"]["addresses"], end["twi"]["nacks"]) == (1, 1)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (json.dumps({**_inputs(), "wind": 1}) + "\n", "step.wind"),
        (json.dumps(_inputs(left=500)) + "\n", "step.counts.left"),
        ("nonsense\n", "step"),
        (json.dumps(_inputs()), "does not end"),
        ("[" * 20_000 + "\n", "longer than"),
    ],
)
def test_a_wrong_line_ends_the_run_with_the_place_it_is_wrong(
    tmp_path: Path, text: str, said: str
) -> None:
    done = _raw(_image(tmp_path, []), SETUP, text)
    assert done.returncode == 2 and said in done.stderr, done.stderr
    assert '"type":"end"' not in done.stdout


def test_a_wrong_setup_or_argument_is_refused_before_anything_runs(tmp_path: Path) -> None:
    image = _image(tmp_path, [])
    done = _raw(image, {**SETUP, "board": "uno"}, "")
    assert (done.returncode, done.stdout) == (2, "") and "setup.board" in done.stderr
    done = subprocess.run(
        [str(avrsim(environment())), "step", "--elf", str(image)],
        cwd="/", env=EMPTY, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert done.returncode == 2 and "--setup is required" in done.stderr


# ---- a sketch reads the sensors back ----------------------------------------------------------

SKETCH = r"""
#include <Arduino.h>
#include <Wire.h>
volatile int32_t left_count = 0;
volatile int16_t accel_x = 0, gyro_y = 0;
volatile uint16_t pack = 0, light = 0;
volatile uint8_t was = 0;
static uint8_t now() { return (((PIND >> 2) & 1) << 1) | ((PIND >> 3) & 1); }
ISR(INT2_vect) {
  static const int8_t step[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
  uint8_t next = now(); left_count += step[(was << 2) | next]; was = next;
}
ISR(INT3_vect, ISR_ALIASOF(INT2_vect));
static void put(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(0x68); Wire.write(reg); Wire.write(value); Wire.endTransmission();
}
static int16_t word16() { int16_t high = Wire.read(); return (high << 8) | (Wire.read() & 0xff); }
void setup() {
  Wire.begin(); Wire.setClock(400000);
  put(0x6B, 0x01); put(0x1A, 0x03); put(0x1B, 0x08);
  was = now(); EICRA = 0x50; EIMSK = 0x0C;
}
void loop() {
  Wire.beginTransmission(0x68); Wire.write(0x3B); Wire.endTransmission(false);
  Wire.requestFrom(0x68, 14);
  accel_x = word16(); word16(); word16(); word16(); word16(); gyro_y = word16(); word16();
  pack = analogRead(A1); light = analogRead(A0);
}
"""
WATCH = [
    {"symbol": "left_count", "type": "int32"},
    {"symbol": "accel_x", "type": "int16"},
    {"symbol": "gyro_y", "type": "int16"},
    {"symbol": "pack", "type": "uint16"},
    {"symbol": "light", "type": "uint16"},
]


@pytest.fixture(scope="module")
def sketch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(environment(), tmp_path_factory.mktemp("sketch"), SKETCH, "micro")


def _forward_then_back() -> list[dict[str, Any]]:
    """120 ms at rest, then 5 counts a millisecond up to 500, and back down to 200."""
    counts = [0] * 120 + [5 * k for k in range(101)] + [500 - 5 * k for k in range(61)] + [200] * 20
    motion: dict[str, Any] = {"accel_g": [-0.25, 0, 0.9], "gyro_dps": [0, 40, 0]}
    return [_inputs(left=n, **motion) for n in counts]


def test_a_sketch_reads_the_motion_the_voltages_and_the_counts_it_is_given(sketch: Path) -> None:
    steps, end = _step(sketch, _forward_then_back(), {**SETUP, "watch": WATCH})
    said = steps[-1]["watch"]
    assert said["accel_x"] == -4096
    assert said["gyro_y"] == 2620
    assert (said["pack"], said["light"]) == (pytest.approx(512, abs=1), pytest.approx(256, abs=1))
    assert said["left_count"] == 200
    # From when the sketch runs: before it, SRAM holds what it held at power-on.
    assert max(step["watch"]["left_count"] for step in steps[100:]) == 500
    assert end["behaviour_evaluable"] and end["timing_evaluable"], end["unmodelled"]


def test_exchanging_the_left_encoder_s_wires_reverses_the_firmware_s_count(sketch: Path) -> None:
    setup = copy.deepcopy({**SETUP, "watch": WATCH})
    left = setup["encoders"]["left"]
    left["a"], left["b"] = left["b"], left["a"]
    steps, end = _step(sketch, _forward_then_back(), setup)
    assert end["encoder_counts"]["left"] == 200
    assert steps[-1]["watch"]["left_count"] == -200
    assert min(step["watch"]["left_count"] for step in steps[100:]) == -500
