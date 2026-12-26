"""Where avr8js acts otherwise than the ATmega32U4's datasheet says, the simulated chip does not.

Each row is a small program in machine code, run by the provisioned simulator as a firmware is, and
read by its summary and its trace. A program tells what it read in a register by sending the byte
through USART1. The section of the datasheet (Atmel-7766) a row holds the chip to is named in it.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from avr_program import RETI, SEI, VECTORS_END, elf, jmp, ldi, lds, store, sts, wait_set
from avrsim_rig import environment, simulate

pytestmark = pytest.mark.integration

#: The sketch's first instruction: the fuses' start-up time after power-on.
START = round(0.065 * 16e6) + 14 + 16_384
PCIFR, EIFR, EIMSK, TIFR0, TIFR1 = 0x3B, 0x3C, 0x3D, 0x35, 0x36
SREG, SPH, SPL = 0x3F, 0x3E, 0x3D  # as OUT and IN name them
TWBR, TWSR, TWDR, TWCR = 0xB8, 0xB9, 0xBB, 0xBC
UCSR1A, UCSR1B, UDR1 = 0xC8, 0xC9, 0xCE
ADCSRA, ADMUX = 0x7A, 0x7C
PCICR, PCMSK0 = 0x68, 0x6B
CLI, RET, SPIN = [0x94F8], [0x9508], [0xCFFF]
INT0, INT6, PCINT0, COMPA1, OVF1, OVF0, UDRE1, TX1, ADC = 1, 7, 9, 17, 20, 23, 26, 27, 29
SENSOR_WRITE = 0x6B << 1
PORTC7_HIGH, PORTC7_LOW = [0x9A47], [0x9847]


def sbi(address: int, bit: int) -> list[int]:
    return [0x9A00 | ((address - 0x20) << 3) | bit]


def cbi(address: int, bit: int) -> list[int]:
    return [0x9800 | ((address - 0x20) << 3) | bit]


def out(port: int, register: int) -> list[int]:
    return [0xB800 | ((port & 0x30) << 5) | (register << 4) | (port & 0x0F)]


def into(register: int, port: int) -> list[int]:
    return [0xB000 | ((port & 0x30) << 5) | (register << 4) | (port & 0x0F)]


def wide(address: int, value: int) -> list[int]:
    """A 16-bit register, its high byte first."""
    return [*store(address + 1, value >> 8), *store(address, value & 0xFF)]


def pause(times: int = 1) -> list[int]:
    """``times`` times about 196,900 cycles (12.3 ms), in r18 to r20."""
    return [*ldi(18, times), *ldi(19, 0), *ldi(20, 0),
            0x954A, 0xF7F1, 0x953A, 0xF7E1, 0x952A, 0xF7D1]  # fmt: skip


def send(register: int) -> list[int]:
    """The register's byte through USART1, once UDRE1 says it can be written."""
    return [*wait_set(UCSR1A, 5), *sts(UDR1, register)]


def tell(*addresses: int) -> list[int]:
    """Read every address first, then send what was read."""
    read = [word for n, address in enumerate(addresses) for word in lds(24 + n, address)]
    return [*read, *store(UCSR1B, 0x08), *(w for n in range(len(addresses)) for w in send(24 + n))]


def image(main: list[int], handlers: dict[int, list[int]] | None = None) -> list[int]:
    """Reset runs ``main`` and stays at its end; each numbered vector runs its handler."""
    table, code, at = [RETI * 2 for _ in range(VECTORS_END // 2)], list[int](), VECTORS_END
    for number, words in (handlers or {}).items():
        table[number] = jmp(at + len(code))
        code += words
    table[0] = jmp(at + len(code))
    return [word for entry in table for word in entry] + code + main + SPIN


def run(
    where: Path,
    main: list[int],
    handlers: dict[int, list[int]] | None = None,
    seconds: float = 0.02,
    functions: dict[str, int] | None = None,
    **scenario: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run ``main`` for ``seconds`` after the start-up time; the summary and the trace."""
    given = {"avrsim_scenario": 1, "bootloader": "none", **scenario}
    given["duration_s"] = START / 16e6 + seconds
    shutil.rmtree(where / "run", ignore_errors=True)
    where.joinpath("run").mkdir()
    file = where / "run" / "program.elf"
    file.write_bytes(elf(image(main, handlers), functions=functions))
    summary, events = simulate(environment(), file, given, where / "run")
    assert summary["evidence_end"] is None
    return summary, events


def told(summary: dict[str, Any]) -> list[int]:
    return [ord(character) for character in summary["usart1"]["text"]]


def edges(events: list[dict[str, Any]], pin: str) -> list[tuple[int, int]]:
    return [(e["c"], e["value"]) for e in events if e["type"] == "pin" and e["pin"] == pin]


def written(events: list[dict[str, Any]], register: str) -> list[int]:
    return [e["c"] for e in events if e["type"] == "timer" and e["register"] == register]


# ---- flags cleared by a one --------------------------------------------------------------------


def test_sbi_and_cbi_on_a_flag_register_touch_the_named_flag_only(tmp_path: Path) -> None:
    # "I/O Memory": SBI and CBI "will only operate on the specified bit, and can therefore be used
    # on registers containing such Status Flags".
    timer = [*store(0x81, 0x01), *pause(), *store(0x81, 0x00)]  # every flag of Timer1 set
    cases = {
        "ocf1a": [*timer, *sbi(TIFR1, 1), *tell(TIFR1)],
        "cbi": [*timer, *cbi(TIFR1, 1), *tell(TIFR1)],
        "all": [*timer, *store(TIFR1, 0x0F), *tell(TIFR1)],
    }
    found = {name: told(run(tmp_path, main)[0]) for name, main in cases.items()}
    assert found == {"ocf1a": [0x0D], "cbi": [0x0F], "all": [0x00]}


def test_sbi_on_an_external_or_pin_change_flag_leaves_the_others_waiting(tmp_path: Path) -> None:
    # Rising edges on PD0 (INT0) and PE6 (INT6), driven by the program; a change on PB4.
    edge = [*store(0x69, 0x03), *store(0x6A, 0x30), *store(EIMSK, 0x41),
            *store(0x2A, 0x01), *store(0x2D, 0x40), *store(0x2B, 0x01),
            *store(0x2E, 0x40)]  # fmt: skip
    change = [*store(PCMSK0, 0x10), *store(0x24, 0x10), *store(0x25, 0x10)]
    cases = {
        "both": [*edge, *tell(EIFR)],
        "int6": [*edge, *sbi(EIFR, 6), *tell(EIFR)],
        "cbi": [*edge, *cbi(EIFR, 6), *tell(EIFR)],
        "another pin change bit": [*change, *sbi(PCIFR, 1), *tell(PCIFR)],
        "pin change": [*change, *sbi(PCIFR, 0), *tell(PCIFR)],
    }
    found = {name: told(run(tmp_path, main)[0]) for name, main in cases.items()}
    assert found == {"both": [0x41], "int6": [0x01], "cbi": [0x41],
                     "another pin change bit": [0x01], "pin change": [0x00]}  # fmt: skip


@pytest.mark.parametrize(
    ("main", "taken"),
    [
        # "PCICR": the enable is PCIE0, whatever PCMSK0 holds in its bit 0.
        ([*SEI, *sbi(0x25, 4), *store(PCICR, 1)], 1),
        ([*store(PCICR, 1), *sbi(0x25, 4), *store(PCICR, 0), *SEI], 0),
        ([*store(PCICR, 1), *sbi(0x25, 4), *store(PCMSK0, 0x10), *SEI], 1),
        ([*SEI, *sbi(0x25, 4), *store(PCMSK0, 0x11)], 0),
    ],
    ids=["enabled after the edge", "disabled again", "mask written while waiting", "never enabled"],
)
def test_a_waiting_pin_change_interrupt_is_held_and_taken_by_pcie0(
    main: list[int], taken: int, tmp_path: Path
) -> None:
    summary, _ = run(tmp_path, [*store(PCMSK0, 0x10), *store(0x24, 0x10), *main], {PCINT0: RETI})
    assert summary["vectors"].get("PCINT0", {"count": 0})["count"] == taken


# ---- timers ------------------------------------------------------------------------------------


def _match_after_lowering(events: list[dict[str, Any]], clock: str) -> int:
    """The cycles from the timer's start to its first match, which raises PC7."""
    return edges(events, "PC7")[0][0] - written(events, clock)[0]


def test_a_count_above_a_lowered_top_goes_on_to_the_maximum_before_it_matches(
    tmp_path: Path,
) -> None:
    # "Clear Timer on Compare Match (CTC) Mode": "the counter will miss the compare match. The
    # counter will then have to count to its maximum value (0xFFFF) and wrap around". "Fast PWM
    # Mode" says it of ICRn. The first match comes at MAX + 1 + the new TOP clocks, whatever the
    # count was when TOP was lowered.
    handler = {COMPA1: [*PORTC7_HIGH, *RETI], 21: [*PORTC7_HIGH, *RETI]}
    ready = [*store(0x27, 0x80), *SEI]
    ctc = [*ready, *wide(0x88, 60_000), *store(0x6F, 0x02), *store(0x81, 0x0B), *pause(),
           *wide(0x88, 1000)]  # fmt: skip
    summary, events = run(tmp_path, [*ctc, *pause(30), *tell(TIFR1)], handler, seconds=0.4)
    waited = _match_after_lowering(events, "TCCR1B")
    assert (65_536 + 1000) * 64 <= waited <= (65_536 + 1000) * 64 + 20
    assert summary["vectors"]["TIMER1_COMPA"]["count"] > 10  # and every 1001 clocks after it
    assert told(summary)[0] & 0x01  # TOV1, at MAX
    fast = [*ready, *wide(0x86, 60_000), *wide(0x88, 500), *store(0x80, 0x02), *store(0x81, 0x1B),
            *pause(), *store(TIFR1, 0x0F), *store(0x6F, 0x02), *wide(0x86, 1000)]  # fmt: skip
    _, events = run(tmp_path, fast, handler, seconds=0.4)
    waited = _match_after_lowering(events, "TCCR1B")
    assert (65_536 + 500) * 64 <= waited <= (65_536 + 500) * 64 + 20
    eight = [*ready, *store(0x47, 250), *store(0x6E, 0x02), *store(0x44, 0x02), *store(0x45, 0x05),
             *pause(), *store(0x47, 20)]  # fmt: skip
    _, events = run(tmp_path, eight, handler, seconds=0.1)
    waited = _match_after_lowering(events, "TCCR0B")
    assert (256 + 20) * 1024 <= waited <= (256 + 20) * 1024 + 20


def test_a_ctc_count_below_its_top_wraps_at_it_and_sets_no_overflow(tmp_path: Path) -> None:
    main = [*wide(0x88, 999), *wide(0x8A, 1500), *store(0x81, 0x09), *pause(), *tell(TIFR1)]
    # "Fast PWM Mode": with TOP below a compare value "a compare match will never occur".
    assert told(run(tmp_path, main)[0]) == [0x0A]  # OCF1A, and OCF1C at 0; not OCF1B, not TOV1


FAST = {"TCCR1A": 0x22, "TCCR1B": 0x1A}  # mode 14, OC1B clear on match, clk/8


@pytest.mark.parametrize(
    ("compare", "inverting", "high"),
    [(0, False, 1), (1, False, 2), (40, False, 41), (0, True, 799), (40, True, 759)],
)
def test_a_fast_pwm_pulse_lasts_one_clock_more_than_its_compare_value(
    compare: int, inverting: bool, high: int, tmp_path: Path
) -> None:
    # "Fast PWM Mode": at BOTTOM "a narrow spike for each TOP+1 timer clock cycle".
    control = 0x32 if inverting else 0x22
    main = [*store(0x24, 0x40), *wide(0x86, 799), *wide(0x8A, 400), *store(0x80, control),
            *store(0x81, 0x1A), *pause(), *wide(0x8A, compare)]  # fmt: skip
    marks = [{"name": "set", "t_s": START / 16e6 + 0.018}]
    summary, _ = run(tmp_path, main, seconds=0.05, markers=marks)
    pin = summary["pwm"]["PB6"]
    assert pin["last_period_cycles"] is not None, pin  # a spike is a pulse, not a stop
    assert abs(pin["last_high_cycles"] - 8 * high) <= 4, pin
    assert abs(pin["last_period_cycles"] - 6400) <= 4 and pin["period_cycles"]["max"] <= 6404
    assert summary["events"][0]["motors_off_cycle"] is None


def test_a_fast_pwm_output_at_top_is_constant_and_one_at_zero_is_never_off(tmp_path: Path) -> None:
    # "Setting the OCRnx equal to TOP will result in a constant high or low output".
    setup = [*store(0x24, 0x40), *wide(0x86, 799)]
    constant = [*setup, *wide(0x8A, 799), *store(0x80, 0x22), *store(0x81, 0x1A), *pause()]
    summary, _ = run(tmp_path, [*constant, *tell(0x23)])
    assert told(summary)[0] & 0x40
    assert summary["pwm"]["PB6"]["high_cycles"] == {"count": 0}
    # At clk/1 the spike lies within an instruction: no figure of the pin can time it, and the
    # motor's enable is still pulsed in every period, so a stop by a compare value of 0 is none.
    # The loop at the end takes two cycles and a period 800, so the spike keeps its place in it.
    for shift in (0, 1):
        spike = [*setup, *wide(0x8A, 400), *store(0x80, 0x22), *store(0x81, 0x19), *pause(),
                 *wide(0x8A, 0), *([0] * shift)]  # fmt: skip
        marks = [{"name": "stop", "t_s": START / 16e6 + 0.012}]
        summary, _ = run(tmp_path, spike, seconds=0.05, markers=marks)
        event, pin = summary["events"][0], summary["pwm"]["PB6"]
        assert event["ocr_zero_cycle"] is not None
        assert event["motors_off_cycle"] is None, (shift, event)
        assert pin["last_high_cycles"] <= 2 and pin["frequency_hz"] is not None, pin
        assert abs(pin["frequency_hz"] - 20_000) < 1
        # Its unit disconnected, the pin stays low: from then on the motor is off.
        ended = [*spike, *pause(), *store(0x80, 0x02)]
        summary, events = run(tmp_path, ended, seconds=0.05, markers=marks)
        since = summary["events"][0]["motors_off_cycle"]
        assert since is not None and abs(since - written(events, "TCCR1A")[-1]) <= 800


def test_motors_that_change_over_in_one_instruction_are_never_both_off(tmp_path: Path) -> None:
    # At clk/8 a period is longer than the hold, so a stop wrongly begun at one would be seen.
    # OC1A clears and OC1B, inverting, sets on the same match: one enable falls as the other rises.
    main = [*store(0x24, 0x60), *wide(0x86, 799), *wide(0x88, 400), *wide(0x8A, 400),
            *store(0x80, 0xB2), *store(0x81, 0x1A)]  # fmt: skip
    marks = [{"name": "running", "t_s": START / 16e6 + 0.001}]
    summary, _ = run(tmp_path, main, markers=marks, motors_off_hold_s=0.0001)
    assert abs(summary["pwm"]["PB5"]["frequency_hz"] - 2_500) < 1
    assert abs(summary["pwm"]["PB6"]["frequency_hz"] - 2_500) < 1
    assert summary["events"][0]["motors_off_cycle"] is None


def test_a_written_count_overrides_the_clocks_of_its_own_instruction(tmp_path: Path) -> None:
    # "Fast PWM", "CTC" and normal mode alike, "Output Compare Unit": a write of TCNTn has priority
    # over the count and blocks the match of the next clock. After TCCR1B is written the count is
    # the number of NOPs; the write of TCNT1L then takes two clocks more, and none of them counts.
    found = {}
    for count in (47, 48, 49, 50):
        main = [*wide(0x8A, 50), *store(0x85, 0x40), *store(0x81, 0x01), *([0] * count),
                *sts(0x84, 16), *tell(TIFR1)]  # fmt: skip
        found[count] = told(run(tmp_path, main)[0])[0] & 0x04
    assert found == {47: 0, 48: 0, 49: 0, 50: 4}


def test_the_c_unit_and_timer0_drive_pb7_in_fast_pwm_as_the_others_do(tmp_path: Path) -> None:
    c = [*store(0x24, 0x80), *wide(0x86, 799), *wide(0x8C, 40), *store(0x80, 0x0A),
         *store(0x81, 0x1A)]  # fmt: skip
    pins = run(tmp_path, c)[0]["pwm"]
    assert "PB7" in pins
    pin = pins["PB7"]
    assert (round(pin["period_cycles"]["mean"]), round(pin["high_cycles"]["mean"])) == (6400, 328)
    zero = [*store(0x24, 0x80), *store(0x47, 0), *store(0x44, 0x83), *store(0x45, 0x02)]
    pin = run(tmp_path, zero)[0]["pwm"]["PB7"]
    assert pin["period_cycles"]["count"] > 100
    assert (round(pin["period_cycles"]["mean"]), round(pin["high_cycles"]["mean"])) == (2048, 8)


def test_a_toggled_output_in_fast_pwm_halves_the_frequency(tmp_path: Path) -> None:
    # Mode 15, OC1A toggled on its match at TOP = OCR1A ("Fast PWM Mode").
    main = [*store(0x24, 0x20), *wide(0x88, 99), *store(0x80, 0x43), *store(0x81, 0x1A)]
    pins = run(tmp_path, main)[0]["pwm"]
    assert "PB5" in pins
    pin = pins["PB5"]
    assert (round(pin["period_cycles"]["mean"]), round(pin["high_cycles"]["mean"])) == (1600, 800)


# ---- the PWM's own measure ---------------------------------------------------------------------

#: Timer1 as the Balboa's library sets it: phase and frequency correct to 400, 20 kHz.
BALBOA = [*store(0x24, 0x60), *wide(0x86, 400), *store(0x80, 0xA0), *store(0x81, 0x11)]


@pytest.mark.parametrize(
    ("stop", "start"),
    [
        (wide(0x8A, 0), wide(0x8A, 200)),
        (wide(0x8A, 400), wide(0x8A, 200)),
        (wide(0x8A, 401), wide(0x8A, 200)),
        (wide(0x8A, 500), wide(0x8A, 200)),
        (store(0x80, 0x80), store(0x80, 0xA0)),
        (store(0x81, 0x10), store(0x81, 0x11)),
    ],
    ids=["at zero", "at top", "just above top", "far above top", "disconnected", "no clock"],
)
def test_the_time_a_pwm_output_is_stopped_is_no_period(
    stop: list[int], start: list[int], tmp_path: Path
) -> None:
    # "Phase and Frequency Correct PWM Mode": at BOTTOM and at TOP the output is constant. Above
    # TOP it is as well: the counter never gets there to match.
    main = [*BALBOA, *wide(0x8A, 200), *pause(), *stop, *pause(), *start, *pause()]
    pin = run(tmp_path, main, seconds=0.04)[0]["pwm"]["PB6"]
    assert abs(pin["frequency_hz"] - 20_000) < 2 and pin["period_cycles"]["max"] <= 804, pin
    assert pin["period_cycles"]["count"] > 450  # both runs of it are measured


@pytest.mark.parametrize("compare", [799, 800, 1000], ids=["at top", "just above", "far above"])
def test_the_time_a_fast_pwm_output_never_matches_is_no_period(
    compare: int, tmp_path: Path
) -> None:
    # "Fast PWM Mode": constant at TOP; above it "a compare match will never occur".
    fast = [*store(0x24, 0x40), *wide(0x86, 799), *wide(0x8A, 400), *store(0x80, 0x22),
            *store(0x81, 0x1A), *pause()]  # fmt: skip
    main = [*fast, *wide(0x8A, compare), *pause(), *wide(0x8A, 400), *pause()]
    pin = run(tmp_path, main, seconds=0.04)[0]["pwm"]["PB6"]
    assert pin["period_cycles"]["max"] <= 6404 and pin["period_cycles"]["count"] > 50, pin


def test_the_time_a_watchdog_reset_takes_is_no_pwm_period(tmp_path: Path) -> None:
    clear = [*store(0x54, 0), *store(0x60, 0x18), *store(0x60, 0x08)]  # WDRF, then 16 ms again
    main = [*clear, *BALBOA, *wide(0x8A, 200)]
    summary, _ = run(tmp_path, main, seconds=0.12)
    assert len(summary["resets"]) > 1
    assert summary["pwm"]["PB6"]["period_cycles"]["max"] <= 804


def test_a_pwm_period_that_is_long_without_a_stop_is_still_counted(tmp_path: Path) -> None:
    # Another TOP is another period, and no stop.
    slow = [*BALBOA, *wide(0x8A, 200), *pause(), *wide(0x86, 4000)]
    found = run(tmp_path, slow, seconds=0.03)[0]["pwm"]["PB6"]["period_cycles"]
    assert 7996 <= found["max"] <= 8004


# ---- the stack pointer and SREG ----------------------------------------------------------------


def stack(value: int) -> list[int]:
    """The stack pointer set as the compiler sets it: SPH, then SPL."""
    return [*ldi(24, value >> 8), *ldi(25, value & 0xFF), *out(SPH, 24), *out(SPL, 25)]


def test_the_stack_pointer_is_read_only_when_both_its_bytes_are_written(tmp_path: Path) -> None:
    summary, _ = run(tmp_path, [*stack(0x0A10), *stack(0x09E0), *stack(0x0A10)])
    assert summary["stack"]["min_sp"] == 0x09E0
    # A push onto a half-written stack pointer is where the part would write too.
    summary, _ = run(tmp_path, [*stack(0x0A10), *ldi(24, 9), *out(SPH, 24), 0x938F])
    assert summary["stack"]["min_sp"] == 0x090F


def test_a_stack_pointer_set_in_another_order_or_by_one_byte_is_still_measured(
    tmp_path: Path,
) -> None:
    # "Stack Pointer": two registers, and no order or pair of writes is asked for. A program that
    # writes SPL first, or SPH alone, has set its stack as much as the compiler's code has.
    high, low = [*ldi(24, 0x09), *out(SPH, 24)], [*ldi(25, 0xE0), *out(SPL, 25)]
    cases = {
        "SPL first": [*low, *high],
        "SPH alone": high,
        "SPH alone, then a pop": [*high, 0x900F],
        "a push between the two": [*ldi(25, 0xE0), *high, 0x938F, *out(SPL, 25)],
        "SPL long after": [*high, *([0] * 8), *low],
    }
    found = {
        name: run(tmp_path, [*stack(0x0A10), *main])[0]["stack"]["min_sp"]
        for name, main in cases.items()
    }
    assert found == {"SPL first": 0x09E0, "SPH alone": 0x0910,
                     "SPH alone, then a pop": 0x0910, "a push between the two": 0x090F,
                     "SPL long after": 0x0910}  # fmt: skip


def test_an_interrupt_whose_frame_crosses_a_page_still_returns_by_its_reti(tmp_path: Path) -> None:
    handler = {OVF0: [*stack(0x09F5), *stack(0x0A15), *RETI]}
    main = [*stack(0x0A17), *store(0x45, 0x02), *store(0x6E, 0x01), *SEI]
    summary, _ = run(tmp_path, main, handler)
    assert summary["vectors_left_without_reti"] == {}
    assert summary["vectors"]["TIMER0_OVF"]["count"] > 100


def test_a_pending_interrupt_waits_one_instruction_after_a_write_of_sreg_sets_i(
    tmp_path: Path,
) -> None:
    # The compiler's frame: SREG kept, CLI, SPH, SREG back, SPL. An interrupt that has waited must
    # find the whole stack pointer (avr-libc's manual, "Why are interrupts re-enabled in the
    # middle of writing the stack pointer?").
    frame = [*into(0, SREG), *CLI, *pause(), *ldi(24, 0x09), *ldi(25, 0xE0),
             *out(SPH, 24), *out(SREG, 0), *out(SPL, 25)]  # fmt: skip
    main = [*stack(0x0A10), *SEI, *store(0x81, 0x01), *store(0x6F, 0x01), *frame]
    handler = {OVF1: [*into(24, SPL), *store(0x6F, 0), *store(UCSR1B, 8), *send(24), *RETI]}
    summary, _ = run(tmp_path, main, handler)
    assert summary["stack"]["min_sp"] == 0x09DE  # the return address below the new frame
    assert told(summary) == [0xDE]


def test_a_write_of_sreg_with_i_already_set_holds_no_interrupt_back(tmp_path: Path) -> None:
    # The wait is for the change: among writes of SREG the interrupt comes when it would among NOPs.
    taken = {}
    for shift in (0, 1):
        for name, word in (("nop", 0x0000), ("sreg", out(SREG, 0)[0])):
            ready = [*store(0x27, 0x80), *store(0x6F, 1), *SEI, *into(0, SREG), *wide(0x84, 0xF000)]
            main = [*ready, *store(0x81, 1), *([0] * shift), *([word] * 6000)]
            _, events = run(tmp_path, main, {OVF1: [*PORTC7_HIGH, *RETI]})
            taken[shift, name] = edges(events, "PC7")[0][0] - written(events, "TCCR1B")[0]
    assert taken[0, "sreg"] == taken[0, "nop"] and taken[1, "sreg"] == taken[1, "nop"]


# ---- probes ------------------------------------------------------------------------------------


def test_a_turn_of_a_loop_at_a_function_s_start_is_no_entry_of_it(tmp_path: Path) -> None:
    # wait: subi r16, 1; brne wait; ret, ten turns: 10 * 3 - 1 + 4 cycles. other returns from the
    # same depth.
    at = VECTORS_END
    wait, other = [0x5001, 0xF7F1, *RET], RET
    main = [*ldi(16, 10), 0x940E, at, 0x940E, at + len(wait), *jmp(at + len(wait) + len(other))]
    summary, _ = run(
        tmp_path, main, {40: wait, 41: other},
        seconds=0.001, functions={"wait": at}, probes=[{"symbol": "wait"}],
    )  # fmt: skip
    probe = summary["probes"]["wait"]
    assert probe["entries"] == probe["duration_cycles"]["count"] or (
        probe["entries"] == probe["duration_cycles"]["count"] + 1
    )
    assert probe["entries"] > 100
    assert (probe["duration_cycles"]["min"], probe["duration_cycles"]["max"]) == (33, 33)
    assert probe["period_cycles"]["min"] == probe["period_cycles"]["max"]


def test_an_entry_that_never_returns_hides_no_later_one_and_recursion_counts(
    tmp_path: Path,
) -> None:
    # leave: called three times from one depth, it drops its return address and jumps back twice,
    # as a longjmp does, then returns.
    at = VECTORS_END
    # dec r16; breq +4 (ret); pop r0; pop r0; jmp main's call; ret
    call = at + 7
    leave = [0x950A, 0xF021, 0x900F, 0x900F, *jmp(call + 1), *RET]
    main = [*ldi(16, 3), 0x940E, at]
    summary, _ = run(
        tmp_path, main, {40: leave}, functions={"leave": at},
        probes=[{"symbol": "leave"}],
    )  # fmt: skip
    probe = summary["probes"]["leave"]
    assert (probe["entries"], probe["duration_cycles"]["count"]) == (3, 1)
    assert probe["duration_cycles"]["max"] == 7  # dec, breq taken, ret
    # The same, after a call of its own has returned (to the ret at at + 9): the entry that is
    # left is still known to be open.
    call = at + 10
    after = [0x940E, at + 9, 0x950A, 0xF021, 0x900F, 0x900F, *jmp(call + 1), *RET, *RET]
    summary, _ = run(
        tmp_path, main, {40: after}, functions={"after": at},
        probes=[{"symbol": "after"}],
    )  # fmt: skip
    probe = summary["probes"]["after"]
    assert (probe["entries"], probe["duration_cycles"]["count"]) == (3, 1)
    # deep: dec r16; breq +2 (ret); call deep; ret: each call is an entry of its own.
    deep = [0x950A, 0xF011, 0x940E, at, *RET]
    summary, _ = run(
        tmp_path, [*ldi(16, 3), 0x940E, at], {40: deep}, functions={"deep": at},
        probes=[{"symbol": "deep"}],
    )  # fmt: skip
    probe = summary["probes"]["deep"]
    assert (probe["entries"], probe["duration_cycles"]["count"]) == (3, 3)
    # inner: dec r16; breq +3; call itself; ret; SPL += 2; jmp the ret. The second entry drops its
    # own return address in one write and ends in the first one's body: only the first returns.
    drop = [*into(24, SPL), 0x5F8E, *out(SPL, 24)]
    inner = [0x950A, 0xF019, 0x940E, at, *RET, *drop, *jmp(at + 4)]
    summary, _ = run(
        tmp_path, [*ldi(16, 2), 0x940E, at], {40: inner}, functions={"inner": at},
        probes=[{"symbol": "inner"}],
    )  # fmt: skip
    probe = summary["probes"]["inner"]
    assert (probe["entries"], probe["duration_cycles"]["count"]) == (2, 1)


# ---- USART1 ------------------------------------------------------------------------------------


def test_the_data_register_empty_interrupt_comes_again_for_a_second_message(tmp_path: Path) -> None:
    # "Transmitter Flags and Interrupts": it "will be executed as long as UDREn is set". The
    # handler sends r21 more bytes, and with none left turns its own interrupt off.
    handler = [0x3050, 0xF021, *sts(UDR1, 21), 0x955A, *RETI, *store(UCSR1B, 0x08), *RETI]
    message = [*ldi(21, 3), *store(UCSR1B, 0x28), *pause()]
    summary, _ = run(tmp_path, [*SEI, *message, *message], {UDRE1: handler}, seconds=0.03)
    assert told(summary) == [3, 2, 1, 3, 2, 1]
    # The transmit complete interrupt is none: its flag "is automatically cleared when a transmit
    # complete interrupt is executed".
    once = [*SEI, *store(UCSR1B, 0x48), *ldi(24, 0x41), *send(24)]
    assert run(tmp_path, once, {TX1: RETI})[0]["vectors"]["USART1_TX"]["count"] == 1


def test_a_byte_written_with_the_transmitter_off_is_not_sent(tmp_path: Path) -> None:
    # "UDRn": it is "when [...] the Transmitter is enabled" that a written byte is sent.
    letters = [*ldi(24, 0x41), *send(24), *send(24)]
    summary, events = run(tmp_path, letters)
    assert summary["usart1"] == {"bytes": 0, "text": "", "text_truncated": False}
    assert not [e for e in events if e["type"] == "usart1"]
    assert any("TXEN1" in line for line in summary["not_shown"])
    summary, _ = run(tmp_path, [*store(UCSR1B, 0x08), *letters])
    assert summary["usart1"]["text"] == "AA"
    assert any("no transmit buffer" in line for line in summary["not_shown"])


def test_a_write_of_ucsr1a_keeps_the_flags_it_cannot_write(tmp_path: Path) -> None:
    # "UCSRnA": UDREn is read-only, TXCn is cleared by a one.
    on = store(UCSR1B, 0x08)
    summary, _ = run(tmp_path, [*on, *store(UCSR1A, 0x02), *ldi(24, 0x41), *send(24)])
    assert summary["usart1"]["text"] == "A"
    sent = [*on, *ldi(24, 0x41), *send(24), *wait_set(UCSR1A, 6)]
    kept, _ = run(tmp_path, [*sent, *store(UCSR1A, 0x00), *tell(UCSR1A)])
    cleared, _ = run(tmp_path, [*sent, *store(UCSR1A, 0x40), *tell(UCSR1A)])
    assert (told(kept), told(cleared)) == ([0x41, 0x60], [0x41, 0x20])


# ---- the ADC's flag ----------------------------------------------------------------------------


def test_a_one_written_to_adif_clears_it_and_a_zero_keeps_it(tmp_path: Path) -> None:
    # "ADCSRA": "ADIF is cleared by writing a logical one to the flag".
    first = [*store(ADMUX, 0x46), *store(ADCSRA, 0xC7), *wait_set(ADCSRA, 4)]
    kept, _ = run(tmp_path, [*first, *store(ADCSRA, 0x87), *tell(ADCSRA)])
    cleared, _ = run(tmp_path, [*first, *store(ADCSRA, 0x97), *tell(ADCSRA)])
    assert (told(kept), told(cleared)) == ([0x97], [0x87])
    # The next conversion is waited for, not the last one's flag: ADSC has cleared.
    again, _ = run(tmp_path, [*first, *store(ADCSRA, 0xD7), *wait_set(ADCSRA, 4), *tell(ADCSRA)])
    assert told(again) == [0x97]
    # Nor is the interrupt it held taken.
    held = [*first, *store(ADCSRA, 0x8F), *store(ADCSRA, 0x9F), *SEI]
    assert "ADC" not in run(tmp_path, held, {ADC: RETI})[0]["vectors"]
    taken, _ = run(tmp_path, [*first, *store(ADCSRA, 0x8F), *SEI], {ADC: RETI})
    assert taken["vectors"]["ADC"]["count"] == 1


def test_idle_sleep_s_own_conversion_clears_no_waiting_flag(tmp_path: Path) -> None:
    # The conversion sleep starts is no write of ADCSRA: the interrupt that waits wakes at once.
    main = [*store(ADMUX, 0x46), *store(ADCSRA, 0xC7), *wait_set(ADCSRA, 4), *store(ADCSRA, 0x8F),
            *store(0x53, 0x01), *SEI, 0x9588, *CLI]  # fmt: skip
    summary, _ = run(tmp_path, main, {ADC: RETI})
    assert summary["sleep"]["idle_entries"] == 1 and summary["sleep"]["cycles_asleep"] < 10


# ---- the two-wire interface --------------------------------------------------------------------

BUS = store(TWBR, 12)  # 400 kHz
BEGIN = [*store(TWCR, 0xA4), *wait_set(TWCR, 7)]
SELECT = [*store(TWDR, SENSOR_WRITE), *store(TWCR, 0x84), *wait_set(TWCR, 7)]


@pytest.mark.parametrize(
    "restart",
    [[*store(TWCR, 0x94), *store(TWCR, 0xA4)], store(TWCR, 0xB4)],
    ids=["a START right after a STOP", "both in one write"],
)
def test_a_start_asked_for_with_a_stop_unsent_follows_it(
    restart: list[int], tmp_path: Path
) -> None:
    # "TWCR", TWSTA: "the TWI waits until a STOP condition is detected, and then generates a new
    # START"; "Master Transmitter Mode": "STOP condition followed by a START condition".
    main = [*BUS, *BEGIN, *SELECT, *restart, *wait_set(TWCR, 7), *tell(TWSR, TWCR)]
    found = told(run(tmp_path, main)[0])
    assert [found[:1], [control & 0x90 for control in found[1:]]] == [[0x08], [0x80]]


def test_a_start_waits_the_stop_s_time_and_can_be_withdrawn(tmp_path: Path) -> None:
    # A STOP and a START are one SCL period each: PC7 is high while the program waits for both.
    slow = [*store(TWBR, 72), *BEGIN, *SELECT, *store(0x27, 0x80)]
    timed = [*slow, *store(TWCR, 0xB4), *PORTC7_HIGH, *wait_set(TWCR, 7), *PORTC7_LOW]
    (rose, _), (fell, _) = edges(run(tmp_path, timed)[1], "PC7")
    assert 310 <= fell - rose <= 330
    for withdrawn in (0x04, 0x00):  # TWSTA cleared before the STOP is sent; the interface off
        main = [*slow, *store(TWCR, 0xB4), *store(TWCR, withdrawn), *pause(), *tell(TWSR, TWCR)]
        assert told(run(tmp_path, main, seconds=0.03)[0]) == [0xF8, withdrawn]
    # Turned on again, the interface owes nothing: its next START is sent.
    off = [*slow, *store(TWCR, 0xB4), *store(TWCR, 0x00), *BEGIN, *tell(TWSR)]
    assert told(run(tmp_path, off)[0]) == [0x08]


def test_a_start_asked_for_with_sda_held_is_sent_once_it_is_let_go(tmp_path: Path) -> None:
    start = START / 16e6
    held = [{"kind": "sda_held", "release": "end", "start_s": start + 0.001, "end_s": start + 0.02}]
    main = [*BUS, *pause(), *store(0x27, 0x80), *store(TWCR, 0xA4), *wait_set(TWCR, 7),
            *PORTC7_HIGH, *tell(TWSR)]  # fmt: skip
    summary, events = run(tmp_path, main, seconds=0.03, faults=held)
    released = round((start + 0.02) * 16e6)
    assert told(summary) == [0x08]
    assert 0 < edges(events, "PC7")[0][0] - released < 200
    # It is tried again after each SCL period: at 100 kHz it ends a whole number of 160 cycles
    # after it was asked for, whenever in one of them SDA was let go.
    slow = [*store(TWBR, 72), *pause(), *store(0x27, 0x80), *store(TWCR, 0xA4), *PORTC7_HIGH,
            *wait_set(TWCR, 7), *PORTC7_LOW]  # fmt: skip
    for later in (0, 50, 100):
        held[0]["end_s"] = start + 0.02 + later / 16e6
        (rose, _), (fell, _) = edges(run(tmp_path, slow, seconds=0.03, faults=held)[1], "PC7")
        assert (fell - rose) % 160 <= 12, (later, fell - rose)


def test_a_byte_written_after_a_not_acknowledge_is_sent(tmp_path: Path) -> None:
    # "Master Transmitter Mode", status 0x20 and 0x30: "Data byte will be transmitted".
    nobody = [*store(TWDR, 0x20), *store(TWCR, 0x84), *wait_set(TWCR, 7)]
    byte = [*store(TWDR, 0x55), *store(TWCR, 0x84), *wait_set(TWCR, 7)]
    main = [*BUS, *BEGIN, *nobody, *lds(20, TWSR), *byte, *lds(21, TWSR), *byte, *lds(22, TWSR)]
    main += [*store(UCSR1B, 0x08), *send(20), *send(21), *send(22)]
    summary, events = run(tmp_path, main)
    assert told(summary) == [0x20, 0x30, 0x30]
    steps = [e["c"] for e in events if e["type"] == "twi"]
    assert len(steps) == 3 and all(b - a >= 9 * 40 for a, b in zip(steps, steps[1:], strict=False))


@pytest.mark.parametrize(("rate", "reported"), [(12, False), (11, True), (0, True)])
def test_a_bus_clock_above_400_khz_is_reported(rate: int, reported: bool, tmp_path: Path) -> None:
    # "2-wire Serial Interface Characteristics", f_SCL: at most 400 kHz. The time is the bus's.
    summary, _ = run(tmp_path, [*store(TWBR, rate), *BEGIN, *SELECT])
    assert ("i2c_clock" in summary["unmodelled"]) is reported
    assert summary["behaviour_evaluable"] is not reported and summary["timing_evaluable"] is True


def test_a_rate_set_without_a_bus_step_is_not_reported(tmp_path: Path) -> None:
    summary, _ = run(tmp_path, [*store(TWBR, 2), *store(TWCR, 0x04), *BUS, *BEGIN])
    assert summary["unmodelled"] == {}
