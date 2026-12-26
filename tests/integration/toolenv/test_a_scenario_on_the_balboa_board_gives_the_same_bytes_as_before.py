"""A scenario on the Balboa board gives, byte for byte, the output it gave at a recorded version.

The simulator's core also runs a board stepped by a caller. This holds the open-loop runs to
the bytes they gave before that was added: a small program in machine code (the same bytes on
every machine) drives the PWM, takes the encoders' interrupts, converts the battery's channel,
reads the inertial sensor over the bus, and is reset by its watchdog, under a scenario that uses
every kind of input and fault a scenario has. The digests below change only with the simulator's
own version. Those of 0.5.0 were the bytes from before the stepping mode. 0.6.0 sends the byte the
program writes after its sensor did not acknowledge, and the START it asks for while SDA is held
once SDA is let go; a watchdog reset is no PWM period.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from avr_program import RETI, SEI, elf, inc, program, store, wait_clear, wait_set
from avrsim_rig import EMPTY, avrsim, environment

pytestmark = pytest.mark.integration

ADCSRA, ADMUX = 0x7A, 0x7C
TWBR, TWDR, TWCR = 0xB8, 0xBB, 0xBC


def _byte(value: int | None, control: int = 0x84) -> list[int]:
    """One bus step: load the data register, start it, wait for its flag."""
    load = [] if value is None else store(TWDR, value)
    return [*load, *store(TWCR, control), *wait_set(TWCR, 7)]


SETUP = [
    *store(0x24, 0x66),  # DDRB: PB1, PB2 (direction), PB5, PB6 (PWM)
    *store(0x87, 0x01), *store(0x86, 0x90),  # ICR1 = 400
    *store(0x89, 0x00), *store(0x88, 0x64),  # OCR1A = 100
    *store(0x8B, 0x01), *store(0x8A, 0x2C),  # OCR1B = 300
    *store(0x80, 0xA2), *store(0x81, 0x11),  # phase correct, TOP = ICR1, clk / 1
    *store(0x6A, 0x10), *store(0x3D, 0x40),  # INT6 on any edge
    *store(0x6B, 0x19), *store(0x68, 0x01),  # PCINT0, 3 and 4
    *store(ADMUX, 0x46),
    *store(TWBR, 12),
    *store(0x60, 0x18), *store(0x60, 0x0C),  # the watchdog's timed sequence: 250 ms, reset
    *SEI,
]  # fmt: skip
STOP = [*store(TWCR, 0x94), *wait_clear(TWCR, 4)]
#: Write CTRL2_G, then read the gyroscope's first two bytes, and convert the battery's channel.
LOOP = [
    *_byte(None, 0xA4), *_byte(0xD6), *_byte(0x11), *_byte(0x58), *STOP,
    *_byte(None, 0xA4), *_byte(0xD6), *_byte(0x22),
    *_byte(None, 0xA4), *_byte(0xD7), *_byte(None, 0xC4), *_byte(None), *STOP,
    *store(ADCSRA, 0xC7),
]  # fmt: skip
SCENARIO = {
    "avrsim_scenario": 1,
    "duration_s": 1.0,
    "imu": {"pitch_rad": [[0, 0.1], [1.0, -0.3]]},
    "encoders": {"left_rev_s": [[0.1, 0], [0.4, 40]], "right_rev_s": [[0, -7.5]]},
    "faults": [
        {"kind": "nack", "device": "lsm6ds33", "start_s": 0.2, "end_s": 0.21},
        {"kind": "stale", "start_s": 0.22, "end_s": 0.25},
        {"kind": "saturated", "sensor": "both", "axes": ["y"], "start_s": 0.26, "end_s": 0.3},
        {"kind": "sda_held", "release": "end", "start_s": 0.5, "end_s": 0.8},
    ],
    "buttons": [{"button": "A", "start_s": 0.15, "end_s": 0.16}],
    "stalls": [{"start_s": 0.12, "end_s": 0.13, "interrupts": True}],
    "markers": [{"name": "late", "t_s": 0.9}],
    "battery_v": 7.0,
    "trace": {"input_edges": True},
}
#: sha256 of the trace and of the summary.
BEFORE = {
    "trace": "4579eb64c73ee9e9fb90be05bb89f7dfd4451e3a49e17e3300879d5594032fca",
    "summary": "4094f88412832426bf29190db9f930cdb22a182f1912e35b248a2bc6c0f1314d",
}


def test_the_open_loop_run_gives_the_bytes_it_gave_before_the_stepping_mode(tmp_path: Path) -> None:
    env = environment()
    image = tmp_path / "program.elf"
    image.write_bytes(elf(program(SETUP, LOOP, [*inc(20), *RETI])))
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps(SCENARIO), encoding="utf-8")
    out = tmp_path / "run.jsonl"
    done = subprocess.run(
        [str(avrsim(env)), "run", "--elf", str(image), "--scenario", str(scenario),
         "--out", str(out)],
        cwd="/", env=EMPTY, capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    written = (tmp_path / "run.summary.json").read_bytes()
    summary = json.loads(written)
    # The run reached what it is here to hold: without these the digests would hold little.
    assert summary["evidence_end"] is None
    causes = [reset["cause"] for reset in summary["resets"]]
    assert causes == ["power_on", "watchdog", "watchdog", "watchdog"]
    assert summary["encoders"]["edges"]["left"] > 100 and summary["encoders"]["edges"]["right"] > 50
    assert {"INT6", "PCINT0"} <= set(summary["vectors"])
    assert summary["twi"]["bytes"] > 1000 and summary["twi"]["nacks"] > 0
    # Compare value 300 at two cycles a step, seen at the end of the instruction the edge falls in.
    assert summary["rig"]["avrsim"] == "0.6.0"
    assert summary["pwm"]["PB6"]["last_high_cycles"] == 601
    assert summary["pwm"]["PB6"]["period_cycles"]["max"] <= 804  # no reset's time among them
    found = {
        "trace": hashlib.sha256(out.read_bytes()).hexdigest(),
        "summary": hashlib.sha256(written).hexdigest(),
    }
    assert found == BEFORE
