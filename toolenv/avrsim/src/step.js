// A run a caller steps: one line of inputs in, one millisecond of the chip, one line out.
//
// The chip, its timing and its reset path are rig.js's; only the board and who drives it differ.
// The caller closes the loop: it moves its own model of the machine by what the driver's outputs
// did in one step and gives the sensors' next values.

import { FREQUENCY_HZ, REG } from './mcu.js';
import { ArduinoMicro, MICRO, MICRO_VERSION, startSketch } from './micro.js';
import { Rig, RigError, Trace } from './rig.js';
import { MAX_DURATION_S, SCENARIO_VERSION, readScenario } from './scenario.js';
import { ANALOG_CHANNELS, readStep } from './setup.js';

/** The version of the lines exchanged, apart from the rig's own. */
export const STEP_VERSION = 1;
export const STEP_CYCLES = FREQUENCY_HZ / 1000;
const BOOT_KEY_ADDRESS = 0x0800;
const BOOT_KEY = 0x7777;

/** What a stepped run does not show, whatever the caller's model. */
export const STEP_NOT_SHOWN = Object.freeze([
  "the caller's model of the machine: what it leaves out or assumes is the caller's to say",
  'inputs change once a millisecond (an encoder\'s edges are spread evenly over it), and the ' +
    "driver's outputs reach the caller as shares of a millisecond: its current's ripple is not shown",
  "the MPU-6050's zero levels, noise, scale errors and vibration, unless the caller adds them; its " +
    "filter has the maker's bandwidth and delay, and a shape the maker does not give; its FIFO, " +
    'interrupt pin and auxiliary bus are not modelled',
  "the driver's dead times, on-resistance and thermal and over-current protection",
  'the encoders are perfect quadrature: no bounce, glitch, missed count or skew between channels',
  "VCC and the ADC's reference stay at exactly 5.000 V whatever the battery; no brown-out",
  "the bootloader's own data written over the start of SRAM, and its few thousand cycles",
  "an unwired input reads low, or high with its pull-up; it does not float",
  'clock tolerance: the crystal is exactly 16 MHz, and the watchdog oscillator and the start-up ' +
    'time-out are typical figures',
  'I2C transfers run at their fastest: no clock stretching, no level-shifter delay',
  'USB is detached, with no host; nothing sends to USART1',
  'ADC conversions are exact',
  "uninitialised SRAM is one seed's pattern (sram_seed)",
  'the stack on paths the run did not execute',
]);

export class SteppedRig extends Rig {
  /**
   * @param {object} elf a loaded ELF
   * @param {object} setup a read setup (setup.js)
   */
  constructor(elf, setup) {
    const scenario = readScenario(
      JSON.stringify({ avrsim_scenario: SCENARIO_VERSION, duration_s: MAX_DURATION_S, ...setup.chip }),
    );
    super(elf, { ...scenario, setup }, new Trace(() => {}, 0));
    this.setup = setup;
    this.watched = setup.watch.map(({ symbol, type, size }) => {
      const found = elf.symbols.get(symbol);
      if (!found || found.type !== 'object') throw new RigError(`${symbol} is not a variable in the ELF`);
      if (found.ambiguous) throw new RigError(`${symbol} names more than one variable in the ELF`);
      if (found.size !== size) throw new RigError(`${symbol} is ${found.size} bytes in the ELF, not ${type}`);
      return { symbol, address: found.value & 0xffff, size, signed: type.startsWith('int') };
    });
    this.steps = 0;
    this.powerOn();
  }

  createBoard(observers) {
    return new ArduinoMicro(this.scenario.setup, observers);
  }

  chipOptions() {
    return { analogChannels: Object.values(this.scenario.setup.analog).map((pin) => ANALOG_CHANNELS[pin]) };
  }

  /** The end of the start-up time: the Micro's bootloader, then the sketch from its vector. */
  release() {
    const { cpu } = this.chip;
    const { data } = cpu;
    const entry = this.resets[this.resets.length - 1];
    this.releaseAt = -1;
    const key = data[BOOT_KEY_ADDRESS] | (data[BOOT_KEY_ADDRESS + 1] << 8);
    data[BOOT_KEY_ADDRESS] = 0;
    data[BOOT_KEY_ADDRESS + 1] = 0;
    if (entry.cause === 'watchdog' && key === BOOT_KEY) {
      this.noteUnmodelled('bootloader_session');
      this.endEvidence('bootloader_session', { why: 'the reset left the key that keeps the bootloader running' });
      return;
    }
    startSketch(this.chip);
    data[REG.SREG] &= 0x7f;
    cpu.pc = 0;
    entry.sketch_start_cycle = cpu.cycles;
    entry.mcusr_at_sketch_start = data[REG.MCUSR];
  }

  /** One millisecond on the inputs in `text` (setup.js readStep); what the board did in it. */
  step(text) {
    const inputs = readStep(text, this.setup, this.board.counts);
    const start = this.steps * STEP_CYCLES;
    const end = start + STEP_CYCLES;
    this.board.begin(inputs, start, end);
    this.runTo(end);
    this.steps += 1;
    const answer = { step: this.steps, driver: this.board.takeDriver(), resets: this.resets.length - 1 };
    answer.imu_reads = this.board.imu.counts.bursts;
    if (this.watched.length) answer.watch = this.watch();
    answer.evidence_end = this.evidenceEnd;
    return answer;
  }

  /** The watched variables as the firmware holds them: its own account, not a measurement. */
  watch() {
    const { data } = this.chip.cpu;
    const found = {};
    for (const { symbol, address, size, signed } of this.watched) {
      let value = 0;
      for (let i = size - 1; i >= 0; i -= 1) value = value * 256 + data[address + i];
      if (signed && value >= 2 ** (8 * size - 1)) value -= 2 ** (8 * size);
      found[symbol] = value;
    }
    return found;
  }

  /** What the whole run can and cannot stand behind. */
  end() {
    const { untimed, unvalued } = this.unevaluable();
    return {
      steps: this.steps,
      evidence_end: this.evidenceEnd,
      timing_evaluable: untimed.length === 0,
      timing_not_evaluable_because: untimed,
      behaviour_evaluable: unvalued.length === 0,
      behaviour_not_evaluable_because: unvalued,
      unmodelled: this.unmodelled,
      resets: this.resets,
      twi: this.twi,
      imu: this.board.imu.counts,
      encoder_counts: this.board.counts,
      stack_minimum_address: this.minSp,
      not_shown: STEP_NOT_SHOWN,
    };
  }
}

export const STEP_BOARD = Object.freeze({ board: MICRO, board_version: MICRO_VERSION, step_version: STEP_VERSION });
