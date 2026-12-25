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
const { MPU6050, GYRO_START_S, SHAPES } = await import(`${SRC}/mpu6050.js`);
const unmodelled = [];
const ended = [];
const make = (shape) => new MPU6050({ onUnmodelled: (what) => unmodelled.push(what),
                                      onEvidenceEnd: (cause) => ended.push(cause) }, shape);
let sensor = make();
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
        write(0x6b, 0x01, 0.1); write(0x1a, 3, 0.1);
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
        write(0x6b, 0); write(0x1a, 3); write(0x1b, {setting << 3}); write(0x1c, {setting << 3});
        out(words(read(0x3b, 14, 0.1)));
    """)
    assert (found[1], found[4]) == (accel, gyro)


def test_a_motion_past_the_range_reads_its_end_and_is_counted() -> None:
    found = _run("""
        move(100, () => [-3, 0, 0], () => [0, 0, 400]);
        write(0x6b, 0); write(0x1a, 3);
        out({ read: words(read(0x3b, 14, 0.1)), saturated: sensor.counts.saturated });
    """)
    assert (found["read"][0], found["read"][6], found["saturated"]) == (-32768, 32767, 2)


#: The register map's table under CONFIG (RM-MPU-6000A 4.3), by setting: the bandwidth in Hz and
#: the delay in ms, of the acceleration and of the turning rate.
TABLE = {1: ((184, 2.0), (188, 1.9)), 2: ((94, 3.0), (98, 2.8)), 3: ((44, 4.9), (42, 4.8)),
         4: ((21, 8.5), (20, 8.3))}  # fmt: skip


@pytest.mark.parametrize("shape", ["one pole", "two poles"])
@pytest.mark.parametrize("setting", TABLE)
def test_each_filter_setting_has_the_maker_s_bandwidth_and_delay_in_either_shape(
    setting: int, shape: str
) -> None:
    (accel_hz, accel_ms), (gyro_hz, gyro_ms) = TABLE[setting]
    # A ramp shows its age: 1 g a second, and 100 deg/s a second. A shake at the bandwidth is
    # down by the square root of two; it is read often enough to see its full size. At 188 Hz the
    # caller's straight lines of a millisecond leave the last few hundredths of it to chance.
    found = _run(f"""
        sensor = make({shape!r});
        move(300, (t) => [t, 0, 0], (t) => [0, 100 * t, 0]);
        write(0x6b, 0); write(0x1a, {setting});
        const aged = words(read(0x3b, 14, 0.3));
        const size = (hz, which) => {{
          sensor.history = [];
          const wave = (t) => Math.sin(2 * Math.PI * hz * t);
          move(500, (t) => [wave(t), 0, 0], (t) => [0, 100 * wave(t), 0]);
          let most = 0;
          for (let k = 200; k < 450; k += 1) {{
            most = Math.max(most, Math.abs(words(read(0x3b, 14, k / 1000 + 1e-5))[which]));
          }}
          return most;
        }};
        out({{ aged, accel: size({accel_hz}, 0), gyro: size({gyro_hz}, 5),
               slow: [size(1, 0), size(1, 5)] }});
    """)
    assert found["aged"][0] == pytest.approx((0.3 - accel_ms / 1000) * 16384, abs=1)
    assert found["aged"][5] == pytest.approx((0.3 - gyro_ms / 1000) * 100 * 131, abs=1)
    assert found["accel"] / 16384 == pytest.approx(0.707, rel=0.03)
    assert found["gyro"] / 13100 == pytest.approx(0.707, rel=0.03)
    assert found["slow"] == pytest.approx([16384, 13100], rel=0.005)


def test_the_two_shapes_differ_where_the_maker_is_silent() -> None:
    # Well above the bandwidth, where the table says nothing, two poles take more away than one.
    found = _run("""
        const size = (shape) => {
          sensor = make(shape);
          const wave = (t) => Math.sin(2 * Math.PI * 130 * t);
          move(500, (t) => [wave(t), 0, 0], () => [0, 0, 0]);
          write(0x6b, 0); write(0x1a, 3);
          let most = 0;
          for (let k = 200; k < 450; k += 1) {
            most = Math.max(most, Math.abs(words(read(0x3b, 14, k / 1000 + 1e-5))[0]));
          }
          return most / 16384;
        };
        out(SHAPES.map(size));
    """)
    one, two = found
    assert 0.2 < one < 0.4 and two < 0.75 * one


@pytest.mark.parametrize("setting", [0, 5, 6, 7])
def test_a_filter_setting_the_model_cannot_follow_ends_the_evidence_at_the_first_reading(
    setting: int,
) -> None:
    found = _run(f"""
        move(200, () => [0, 0, 1], () => [0, 50, 0]);
        write(0x6b, 0); write(0x1a, {setting});
        const identity = read(0x75, 1, 0.1);
        const before = [...ended];
        out({{ identity, before, values: words(read(0x3b, 14, 0.1)), ended }});
    """)
    assert found["identity"] == [0x68] and found["before"] == []
    assert found["ended"] == ["mpu6050_filter"] and found["values"] == [0] * 7


def test_a_jolt_back_and_forth_each_millisecond_is_smoothed_away() -> None:
    found = _run("""
        const jolts = (t) => (Math.round(t * 1000) % 2 ? 1 : -1);
        move(300, (t) => [jolts(t), 0, 0], (t) => [0, 100 * jolts(t), 0]);
        write(0x6b, 0); write(0x1a, 3);
        const seen = [];
        for (let k = 200; k < 290; k += 1) seen.push(words(read(0x3b, 14, k / 1000)));
        out([0, 5].map((i) => Math.max(...seen.map((one) => Math.abs(one[i])))));
    """)
    assert max(found[0] / 16384, found[1] / 13100) < 0.1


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
        write(0x6b, 0); write(0x1a, 3);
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


def test_a_zero_over_an_offset_the_maker_set_is_reported_as_any_other_value() -> None:
    found = _run("""
        write(0x6b, 0); write(0x38, 0); write(0x6a, 0);
        const clean = [...unmodelled];
        write(0x06, 0); write(0x18, 0);
        out({ clean, reported: [...unmodelled] });
    """)
    assert found["clean"] == [], "a register that starts at zero is left as it was"
    assert found["reported"] == ["mpu6050:0x06", "mpu6050:0x18"]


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
