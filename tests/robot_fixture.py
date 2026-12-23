"""A small balancing robot for the tests: its parts, its drawing and its firmware.

Nothing of it is any run's design: the masses, the sizes and the pins are made up for the tests,
the firmware is a short sketch built where it is used, and the netlist is written here in the
form KiCad exports one.
"""

from __future__ import annotations

import copy
import json
import struct
from pathlib import Path
from typing import Any


def stated(value: Any, unit: str) -> dict[str, Any]:
    return {"value": value, "unit": unit, "source": "the test's own robot"}


def assumed(value: float, unit: str, low: float, high: float) -> dict[str, Any]:
    return {"value": value, "unit": unit, "assumed": True, "range": [low, high], "why": "a test"}


def said(value: str) -> dict[str, Any]:
    return {"value": value, "source": "the test's own sketch"}


def way(value: str, *others: str) -> dict[str, Any]:
    return {"value": value, "assumed": True, "options": [value, *others], "why": "a test"}


PARTS = """item\tmass_kg\tx_mm\ty_mm\tz_mm\tgroup
frame\t0.300\t0\t0\t60\tbody
pack\t0.120\t0\t0\t90\tbody
left motor\t0.090\t0\t36\t0\tbody
right motor\t0.090\t0\t-36\t0\tbody
left wheel\t0.030\t0\t80\t0\twheel
right wheel\t0.030\t0\t-80\t0\twheel
"""


def _pad(x: int) -> dict[str, Any]:
    """A bumper across the robot, whose lower outer edge stops the fall."""
    corners = [[x * a, y, z] for a in (1.0, 1.2) for y in (-60, 60) for z in (-10, 10)]
    return stated(corners, "mm")


ROBOT: dict[str, Any] = {
    "robotsim_robot": 1,
    "name": "test robot",
    "parts": {"file": "parts.tsv"},
    "own": {
        "frame": {"box": stated([40, 120, 120], "mm")},
        "left wheel": {"cylinder_along_y": stated([40, 4], "mm")},
        "right wheel": {"cylinder_along_y": stated([40, 4], "mm")},
    },
    "wheels": {
        "radius": stated(40, "mm"),
        "width": stated(4, "mm"),
        "track": stated(160, "mm"),
        "friction": assumed(1.0, "1", 0.4, 1.2),
        "rolling_resistance": assumed(0.0, "1", 0, 0.05),
    },
    "contacts": {
        "hulls": {"front bumper": _pad(50), "rear bumper": _pad(-50)},
        "friction": assumed(0.6, "1", 0.3, 1.0),
        "stiffness_time": assumed(5, "ms", 2, 20),
    },
    "imu": {
        "place": stated([0, 0, 100], "mm"),
        "mounting": way("x forward, z up", "x back, z up", "x left, z up"),
    },
    "motor": {
        "torque_constant": stated(0.25, "N*m/A"),
        "back_emf_constant": stated(0.5, "V*s/rad"),
        "resistance": stated(6.5, "ohm"),
        "driver_resistance": stated(0.5, "ohm"),
        "gear_ratio": stated(34, "1"),
        "rotor_inertia": assumed(6e-7, "kg*m**2", 1e-7, 2e-6),
        "rotor_turns": {"value": "with the shaft", "source": "the test's own robot"},
        "counts_per_turn": stated(1632, "1"),
        "friction_torque": assumed(0.0, "N*m", 0, 0.08),
        "gear_play": assumed(0.0, "deg", 0, 3),
        "red_positive_turns": way("counterclockwise", "clockwise"),
        "a_leads_b_turning": way("counterclockwise", "clockwise"),
    },
    "motors": {
        "M1": {"value": "left", "source": "the test's own robot"},
        "M2": {"value": "right", "source": "the test's own robot"},
    },
    "battery": {
        "voltage": stated(7.4, "V"),
        "resistance": assumed(0.1, "ohm", 0, 0.5),
        "logic_current": stated(0.1, "A"),
    },
    "analog": {"/LIGHT": stated(1.0, "V")},
    "firmware": {
        "self_check": said("failed_checks:uint8"),
        "mounting": said("x forward, z up"),
        "drives_forward": {"left": said("IN1 high"), "right": said("IN2 high")},
        "counts": {
            "left": {"variable": said("count_left:int32"), "rolling_forward": said("up")},
            "right": {"variable": said("count_right:int32"), "rolling_forward": said("down")},
        },
        "update_period": stated(5, "ms"),
    },
}

VALUES = {
    "U1": "Arduino Micro",
    "U2": "TB6612FNG carrier",
    "U3": "MPU-6050 breakout",
    "M1": "gearmotor with encoder",
    "M2": "gearmotor with encoder",
    "R1": "20k 0.1%",
    "R2": "10k 0.1%",
    "Q1": "light sensor",
}
#: Each net's pins, as (part, pin number, pin function). Not every pin is where a likely
#: firmware would put it: the pins are the drawing's to give.
NETS: dict[str, list[tuple[str, str, str]]] = {
    "+5V": [("U1", "27", "+5V_27"), ("U2", "VCC", "VCC_VCC"), ("U2", "STBY", "STBY_STBY")],
    "GND": [("U1", "29", "GND_29"), ("R2", "2", ""), ("U3", "AD0", "AD0_AD0")],
    "VSW": [("U1", "30", "VIN_30"), ("U2", "VMOT", "VMOT_VMOT"), ("R1", "1", "")],
    "/L_A": [("M1", "5", "A_yellow_5"), ("U1", "4", "D0/RX_(PD2_INT2)_4")],
    "/L_B": [("M1", "6", "B_white_6"), ("U1", "3", "D1/TX_(PD3_INT3)_3")],
    "/R_A": [("M2", "5", "A_yellow_5"), ("U1", "12", "D7_(PE6_INT6)_12")],
    "/R_B": [("M2", "6", "B_white_6"), ("U1", "16", "D11_(PB7_PCINT7)_16")],
    "/SCL": [("U1", "8", "D3/SCL_(PD0)_8"), ("U3", "SCL", "SCL_SCL")],
    "/SDA": [("U1", "7", "D2/SDA_(PD1)_7"), ("U3", "SDA", "SDA_SDA")],
    "/L_RED": [("M1", "1", "M1_red_1"), ("U2", "AO1", "AO1_AO1")],
    "/L_BLACK": [("M1", "2", "M2_black_2"), ("U2", "AO2", "AO2_AO2")],
    "/R_RED": [("M2", "1", "M1_red_1"), ("U2", "BO1", "BO1_BO1")],
    "/R_BLACK": [("M2", "2", "M2_black_2"), ("U2", "BO2", "BO2_BO2")],
    "/AIN1": [("U1", "9", "D4_(PD4)_9"), ("U2", "AIN1", "AIN1_AIN1")],
    "/AIN2": [("U1", "10", "D5_(PC6)_10"), ("U2", "AIN2", "AIN2_AIN2")],
    "/BIN1": [("U1", "11", "D6_(PD7)_11"), ("U2", "BIN1", "BIN1_BIN1")],
    "/BIN2": [("U1", "17", "D12_(PD6)_17"), ("U2", "BIN2", "BIN2_BIN2")],
    "/PWMA": [("U1", "14", "D9_(PB5_OC1A)_14"), ("U2", "PWMA", "PWMA_PWMA")],
    "/PWMB": [("U1", "15", "D10_(PB6_OC1B)_15"), ("U2", "PWMB", "PWMB_PWMB")],
    "/PACK": [("U1", "18", "A0_(D18_PF7_ADC7)_18"), ("R1", "2", ""), ("R2", "1", "")],
    "/LIGHT": [("U1", "19", "A1_(D19_PF6_ADC6)_19"), ("Q1", "1", "OUT_1")],
    "unconnected-(U1-A3-Pad21)": [("U1", "21", "A3_(D21_PF4)_21")],
}


def netlist(nets: dict[str, list[tuple[str, str, str]]], values: dict[str, str]) -> str:
    """The nets and parts in the form KiCad exports them."""
    parts = "".join(
        f'\n\t\t(comp\n\t\t\t(ref "{ref}")\n\t\t\t(value "{value}"))'
        for ref, value in values.items()
    )
    joined = ""
    for code, (name, nodes) in enumerate(nets.items(), start=1):
        joined += (
            f'\n\t\t(net\n\t\t\t(code "{code}")\n\t\t\t(name "{name}")\n\t\t\t(class "Default")'
        )
        for ref, pin, function in nodes:
            named = f' (pinfunction "{function}")' if function else ""
            joined += f'\n\t\t\t(node (ref "{ref}") (pin "{pin}"){named} (pintype "passive"))'
        joined += ")"
    return f'(export\n\t(version "E")\n\t(components{parts})\n\t(nets{joined}))\n'


def swapped(first: str, second: str) -> dict[str, list[tuple[str, str, str]]]:
    """The nets with the motor leads (M1, M2) of two nets exchanged, the rest as drawn."""
    nets = copy.deepcopy(NETS)

    def leads(name: str) -> list[tuple[str, str, str]]:
        return [node for node in NETS[name] if node[0].startswith("M")]

    for name, other in ((first, second), (second, first)):
        nets[name] = [node for node in NETS[name] if node not in leads(name)] + leads(other)
    return nets


def tetrahedron(top: float = 90) -> bytes:
    """A closed shape as a binary STL: eighty bytes, a count, and fifty bytes a face."""
    corners = [(0, 0, -200), (90, 0, -200), (0, 90, -200), (0, 0, top)]
    faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    body = b"".join(
        struct.pack("<12fH", 0, 0, 0, *(float(v) for i in face for v in corners[i]), 0)
        for face in faces
    )
    return b"\0" * 80 + struct.pack("<I", len(faces)) + body


def write_robot(
    where: Path,
    robot: dict[str, Any] | None = None,
    nets: dict[str, list[tuple[str, str, str]]] | None = None,
    parts: str = PARTS,
) -> tuple[Path, Path]:
    """Write a robot's files into ``where``: the description's path and the netlist's."""
    where.mkdir(parents=True, exist_ok=True)
    (where / "parts.tsv").write_text(parts, encoding="utf-8")
    description = where / "robot.json"
    description.write_text(json.dumps(robot or ROBOT), encoding="utf-8")
    drawing = where / "wiring.net"
    drawing.write_text(netlist(nets or NETS, VALUES), encoding="utf-8")
    return description, drawing


#: A balancing firmware on the pins above: a fixed 200 Hz loop on Timer3, the encoders on their
#: interrupts, the tilt from the gyroscope held to the accelerometer, and a state feedback.
#: ``count_left`` and ``count_right`` are its own encoder counts, and ``failed_checks`` counts
#: the readings of its inertial sensor that hold no gravity.
SKETCH = r"""
#include <Arduino.h>
#include <Wire.h>

volatile int32_t count_left = 0, count_right = 0;
volatile uint8_t was_left = 0, was_right = 0;
volatile uint16_t pack_raw = 0, light_raw = 0;
volatile uint8_t failed_checks = 0;

static int8_t turn(uint8_t was, uint8_t now) {
  static const int8_t step[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
  return step[(was << 2) | now];
}
static uint8_t left_now() { return (((PIND >> 2) & 1) << 1) | ((PIND >> 3) & 1); }
static uint8_t right_now() { return (((PINE >> 6) & 1) << 1) | ((PINB >> 7) & 1); }
ISR(INT2_vect) { uint8_t n = left_now(); count_left += turn(was_left, n); was_left = n; }
ISR(INT3_vect, ISR_ALIASOF(INT2_vect));
ISR(INT6_vect) { uint8_t n = right_now(); count_right += turn(was_right, n); was_right = n; }
ISR(PCINT0_vect, ISR_ALIASOF(INT6_vect));

static void put(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(0x68); Wire.write(reg); Wire.write(value); Wire.endTransmission();
}
static int16_t word16() { int16_t high = Wire.read(); return (high << 8) | (Wire.read() & 0xff); }

static void drive(uint8_t in1, uint8_t in2, volatile uint16_t &compare, float volts) {
  float duty = fabs(volts) / 7.4f;
  if (duty > 1.0f) duty = 1.0f;
  digitalWrite(in1, volts >= 0); digitalWrite(in2, volts < 0);
  compare = (uint16_t)(duty * 400);
}

void setup() {
  pinMode(4, OUTPUT); pinMode(5, OUTPUT); pinMode(6, OUTPUT); pinMode(12, OUTPUT);
  pinMode(9, OUTPUT); pinMode(10, OUTPUT);
  TCCR1A = 0xA0; TCCR1B = 0x11; ICR1 = 400;  // 20 kHz on both channels
  Wire.begin(); Wire.setClock(400000);
  put(0x6B, 0x01); put(0x1A, 0x03); put(0x1B, 0x08);
  pack_raw = analogRead(A0); light_raw = analogRead(A1);
  delay(100);
  was_left = left_now(); was_right = right_now();
  EICRA = 0x50; EICRB = 0x10; EIMSK = 0x4C; PCMSK0 = 0x80; PCICR = 1;
}

void loop() {
  static float tilt = 0, before = 0;
  static uint32_t next = 0;
  static bool first = true;
  while ((int32_t)(micros() - next) < 0) {}
  next = micros() + 5000 - (first ? 0 : (micros() - next));
  Wire.beginTransmission(0x68); Wire.write(0x3B); Wire.endTransmission(false);
  Wire.requestFrom(0x68, 14);
  int16_t ax = word16(); word16(); int16_t az = word16(); word16();
  word16(); int16_t gy = word16(); word16();
  if (ax == 0 && az == 0) failed_checks++;
  float leaning = atan2((float)-ax, (float)az);
  float rate = gy / 65.5f * 0.0174533f;
  tilt = first ? leaning : 0.995f * (tilt + rate * 0.005f) + 0.005f * leaning;
  int32_t left, right;
  noInterrupts(); left = count_left; right = count_right; interrupts();
  float wheel = (left - right) * 0.5f * (6.2831853f / 1632.0f);
  float speed = first ? 0 : (wheel - before) / 0.005f;
  before = wheel; first = false;
  float volts = 65.0f * tilt + 7.0f * rate + 0.6f * wheel + 0.9f * speed;
  drive(4, 5, OCR1A, volts); drive(6, 12, OCR1B, -volts);
}
"""
