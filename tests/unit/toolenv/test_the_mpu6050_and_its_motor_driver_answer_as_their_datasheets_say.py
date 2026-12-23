"""The stepped board's MPU-6050 and TB6612FNG answer as their datasheets say they do.

The inertial sensor is a register file given the caller's motion once a millisecond: what
firmware reads follows from the registers it wrote (InvenSense's RM-MPU-6000A and
PS-MPU-6000A). The motor driver is the table "H-SW Control Function" of Toshiba's datasheet.
"""

from __future__ import annotations

from typing import Any

import pytest
from avrsim_node import evaluate

SENSOR = """
const { MPU6050, GYRO_START_S } = await import(`${SRC}/mpu6050.js`);
const unmodelled = [];
const sensor = new MPU6050({ onUnmodelled: (what) => unmodelled.push(what) });
const write = (register, value, t = 0) => {
  sensor.begin(true); sensor.write(register, t); sensor.write(value, t);
};
const read = (register, n, t) => {
  sensor.begin(true); sensor.write(register, t); sensor.begin(false);
  return Array.from({ length: n }, () => sensor.read(t));
};
const words = (bytes) => bytes.reduce(
  (all, byte, i) => (i % 2 ? all : [...all, ((byte << 8) | bytes[i + 1]) << 16 >> 16]), []);
/** The motion a(t), w(t) given each millisecond to `end`, as a caller gives it. */
const move = (end, a, w) => {
  for (let k = 0; k <= end; k += 1) sensor.move(k / 1000, a(k / 1000), w(k / 1000));
};
"""


def _run(body: str) -> Any:
    return evaluate(SENSOR + body)


def test_it_wakes_asleep_and_measures_nothing_until_it_is_woken_and_has_started() -> None:
    found = _run("""
        move(200, () => [0, 0, 1], () => [0, 50, 0]);
        const identity = [...read(0x75, 1, 0.05), ...read(0x6b, 1, 0.05)];
        const before = [...identity, words(read(0x3b, 14, 0.05))];
        write(0x6b, 0x01, 0.1);
        const starting = words(read(0x3b, 14, 0.12));
        const running = words(read(0x3b, 14, 0.15));
        out({ before, starting, running, early: sensor.counts.reads_before_start });
    """)
    assert found["before"] == [0x68, 0x40, [0] * 7]
    assert found["starting"] == [0] * 7
    # 1 g is 16384 counts and 50 deg/s 6550, at the ranges it wakes in; 25 degC reads -3920.
    assert found["running"] == [0, 0, 16384, -3920, 0, 6550, 0]
    assert found["early"] == 2


@pytest.mark.parametrize(
    ("setting", "accel", "gyro"),
    [(0, 16384, 13100), (1, 8192, 6550), (2, 4096, 3280), (3, 2048, 1640)],
)
def test_each_full_scale_has_its_own_counts(setting: int, accel: int, gyro: int) -> None:
    found = _run(f"""
        move(100, () => [0, 1, 0], () => [100, 0, 0]);
        write(0x6b, 0); write(0x1b, {setting << 3}); write(0x1c, {setting << 3});
        out(words(read(0x3b, 14, 0.1)));
    """)
    assert (found[1], found[4]) == (accel, gyro)


def test_a_motion_past_the_range_reads_its_end_and_is_counted() -> None:
    found = _run("""
        move(100, () => [-3, 0, 0], () => [0, 0, 400]);
        write(0x6b, 0);
        out({ read: words(read(0x3b, 14, 0.1)), saturated: sensor.counts.saturated });
    """)
    assert (found["read"][0], found["read"][6], found["saturated"]) == (-32768, 32767, 2)


@pytest.mark.parametrize(
    ("filter_setting", "accel_ms", "gyro_ms"),
    [(1, 2.0, 1.9), (3, 4.9, 4.8), (6, 19.0, 18.6)],
)
def test_a_reading_is_as_old_as_the_chosen_filter_makes_it(
    filter_setting: int, accel_ms: float, gyro_ms: float
) -> None:
    # A ramp shows its age: 1 g a second, and 100 deg/s a second.
    found = _run(f"""
        move(200, (t) => [t, 0, 0], (t) => [0, 100 * t, 0]);
        write(0x6b, 0); write(0x1a, {filter_setting});
        out(words(read(0x3b, 14, 0.2)));
    """)
    assert found[0] == pytest.approx((0.2 - accel_ms / 1000) * 16384, abs=1)
    assert found[5] == pytest.approx((0.2 - gyro_ms / 1000) * 100 * 131, abs=1)


def test_the_filter_smooths_a_fast_shake_and_lets_a_slow_one_through() -> None:
    # Setting 3 is 44 Hz for acceleration and 42 Hz for the rate (RM 4.3): there a shake's
    # size is down by a square root of two; a millisecond's jolt back and forth is gone.
    found = _run("""
        const size = (filter, wave) => {
          sensor.history = [];
          move(700, (t) => [wave(t), 0, 0], (t) => [0, 100 * wave(t), 0]);
          write(0x6b, 0); write(0x1a, filter);
          const seen = [];
          for (let k = 400; k < 650; k += 1) seen.push(words(read(0x3b, 14, k / 1000)));
          return [0, 5].map((i) => Math.max(...seen.map((one) => Math.abs(one[i]))));
        };
        const sine = (hz) => (t) => Math.sin(2 * Math.PI * hz * t);
        const jolts = (t) => (Math.round(t * 1000) % 2 ? 1 : -1);
        out({ slow: size(3, sine(2)), corner: size(3, sine(43)), jolted: size(3, jolts),
              open: size(0, jolts) });
    """)
    full = [16384, 13100]
    share = {k: [a / b for a, b in zip(v, full, strict=True)] for k, v in found.items()}
    assert share["slow"] == pytest.approx([1, 1], abs=0.01)
    assert share["corner"] == pytest.approx([0.707, 0.707], abs=0.05)
    assert max(share["jolted"]) < 0.06
    # Off, the accelerometer is not smoothed at all; the gyroscope still is, at 256 Hz.
    assert share["open"][0] == pytest.approx(1, abs=0.05) and share["open"][1] < 0.06


def test_the_sample_divider_holds_a_reading_until_the_next_sample() -> None:
    found = _run("""
        move(300, () => [0, 0, 0], (t) => [0, 100 * t, 0]);
        write(0x6b, 0); write(0x1a, 3); write(0x19, 9);  // 1 kHz / 10
        out([0.2001, 0.2089, 0.2101].map((t) => words(read(0x3b, 14, t))[5]));
    """)
    assert found[0] == found[1] == pytest.approx((0.2 - 0.0048) * 13100, abs=1)
    assert found[2] == pytest.approx((0.21 - 0.0048) * 13100, abs=1)


def test_a_burst_is_of_one_sample_however_long_it_takes() -> None:
    found = _run("""
        move(300, (t) => [t, t, t], (t) => [0, 0, 0]);
        write(0x6b, 0);
        sensor.begin(true); sensor.write(0x3b, 0.1); sensor.begin(false);
        out(words(Array.from({ length: 6 }, (_, i) => sensor.read(0.1 + i * 0.01))));
    """)
    assert found[0] == found[1] == found[2] != 0


def test_a_register_with_no_effect_here_is_reported_and_a_reset_puts_it_to_sleep_again() -> None:
    found = _run("""
        write(0x6b, 0); write(0x1b, 0x18);
        const clean = [...unmodelled];
        write(0x38, 0x01); write(0x1b, 0xe0); read(0x3a, 1, 0.1);
        const reported = [...unmodelled];
        write(0x6b, 0x80, 0.1);
        out({ clean, reported, after: [read(0x6b, 1, 0.2)[0], read(0x1b, 1, 0.2)[0]] });
    """)
    assert found["clean"] == []
    assert found["reported"] == ["mpu6050:0x38", "mpu6050:0x1B", "mpu6050:0x3A"]
    assert found["after"] == [0x40, 0]


def test_the_motor_driver_follows_its_datasheet_s_table() -> None:
    found = evaluate("""
        const { driverState, isUnlisted } = await import(`${SRC}/tb6612fng.js`);
        const table = {};
        for (let n = 0; n < 16; n += 1) {
          const levels = [(n >> 3) & 1, (n >> 2) & 1, (n >> 1) & 1, n & 1];
          table[levels.join('')] = [driverState(...levels), isUnlisted(...levels)];
        }
        out(table);
    """)
    # STBY, IN1, IN2, PWM.
    states = {key: state for key, (state, _) in found.items()}
    assert states == {
        **{f"0{n:03b}": "standby" for n in range(8)},
        "1000": "off", "1001": "off",
        "1010": "brake", "1011": "reverse",
        "1100": "brake", "1101": "forward",
        "1110": "brake", "1111": "brake",
    }  # fmt: skip
    assert [key for key, (_, unlisted) in found.items() if unlisted] == ["1000"]
