// The `arduino_micro` board model: an ATmega32U4 on an Arduino Micro with an MPU-6050, a
// TB6612FNG motor driver, quadrature encoders and analog inputs, on the pins a setup names.
//
// Unlike balboa32u4 nothing here is wired by itself: the setup (setup.js) says which pin each
// signal reaches, and the caller gives the sensors' inputs step by step.
//
// - The MPU-6050 answers at 0x68 only where its SCL and SDA reach the chip's own two-wire pins,
//   PD0 and PD1; the breakout's pull-ups hold both high.
// - An encoder's count goes up as its A leads its B: (A, B) 00, 10, 11, 01. A step's counts are
//   spread evenly over the step. The outputs drive their pins high and low by themselves.
// - The driver is read off its own input pins' levels as time spent in each of its states
//   (tb6612fng.js): a pin is high when the chip drives it high or pulls it up (the driver's
//   200 kOhm pull-down is weaker), and low otherwise.
// - The reset path is the Micro's Caterina bootloader (Caterina.c, high fuse 0xD8): it runs
//   first after every reset, clears MCUSR and the word at 0x0800, stops the watchdog, and starts
//   the sketch at once after a power-on or a watchdog reset.

import { ANALOG_CHANNELS } from './setup.js';
import { MPU6050, MPU6050_ADDRESS } from './mpu6050.js';
import { FREQUENCY_HZ, REG } from './mcu.js';
import { DRIVER_STATES, driverState, isUnlisted } from './tb6612fng.js';

export const MICRO = 'arduino_micro';
export const MICRO_VERSION = 1;
const QUADRATURE = [
  [0, 0],
  [1, 0],
  [1, 1],
  [0, 1],
];
const split = (pin) => [pin[1], Number(pin[2])];

export class ArduinoMicro {
  /**
   * @param {object} setup a read setup (setup.js)
   * @param {{onUnmodelled?: Function, onEvidenceEnd?: Function}} observers
   */
  constructor(setup, observers = {}) {
    this.setup = setup;
    this.onUnmodelled = observers.onUnmodelled ?? (() => {});
    this.chip = null;
    this.imu = new MPU6050({ ...observers, onUnmodelled: this.onUnmodelled }, setup.imu.filter);
    this.selected = null;
    this.counts = {};
    this.edges = [];
    this.due = 0;
    for (const name of Object.keys(setup.encoders)) this.counts[name] = 0;
    this.analog = Object.fromEntries(Object.keys(setup.analog).map((name) => [name, 0]));
    this.driven = {};
    for (const pin of [setup.imu.scl, setup.imu.sda, ...Object.values(setup.encoders).flatMap(({ a, b }) => [a, b])]) {
      if (pin) this.driven[pin[1]] = (this.driven[pin[1]] ?? 0) | (1 << Number(pin[2]));
    }
    this.driver = { since: 0, states: { a: 'standby', b: 'standby' }, unlisted: { a: false, b: false } };
    this.clearDriver();
    const wired = setup.imu.scl === 'PD0' && setup.imu.sda === 'PD1';
    this.bus = {
      held: () => false,
      start: () => true,
      stop: () => {
        this.selected = null;
        return true;
      },
      lost: () => {
        this.selected = null;
      },
      connect: (address, write) => {
        this.selected = wired && address === MPU6050_ADDRESS ? this.imu : null;
        this.selected?.begin(write);
        return this.selected !== null;
      },
      write: (value) => (this.selected ? this.selected.write(value, this.now()) : false),
      read: () => (this.selected ? this.selected.read(this.now()) : 0xff),
    };
  }

  get lastGyroReady() {
    return this.imu.lastGyroReady;
  }

  now() {
    return this.chip.cpu.cycles / FREQUENCY_HZ;
  }

  /** Wire the board to a chip just out of reset. */
  attach(chip) {
    this.chip = chip;
    this.selected = null;
    for (const [letter, port] of Object.entries(chip.ports)) {
      const driven = this.driven[letter] ?? 0;
      port.addListener(() => {
        const ddr = chip.cpu.data[port.portConfig.DDR];
        const out = chip.cpu.data[port.portConfig.PORT];
        // The two-wire lines are open drain: pulling one low is not driving against the board.
        const against = ddr & driven & ~(letter === 'D' ? 0x03 & ~out : 0);
        if (against) this.onUnmodelled('output_against_a_driven_pin');
        for (let index = 0; index < 8; index += 1) {
          const bit = 1 << index;
          if (!(driven & bit) && !(ddr & bit)) port.setPin(index, !!(out & bit));
        }
        this.driverChanged();
      });
    }
    for (const pin of [this.setup.imu.scl, this.setup.imu.sda]) if (pin) this.setPin(pin, 1);
    for (const name of Object.keys(this.counts)) this.show(name);
    this.applyAnalog();
    this.driverChanged();
  }

  setPin(pin, value) {
    const [letter, index] = split(pin);
    this.chip.ports[letter].setPin(index, !!value);
  }

  show(name) {
    const { a, b } = this.setup.encoders[name];
    const [levelA, levelB] = QUADRATURE[((this.counts[name] % 4) + 4) % 4];
    if (a) this.setPin(a, levelA);
    if (b) this.setPin(b, levelB);
  }

  applyAnalog() {
    for (const [name, pin] of Object.entries(this.setup.analog)) {
      this.chip.adc.channelValues[ANALOG_CHANNELS[pin]] = this.analog[name];
    }
  }

  /** Take a step's inputs (setup.js readStep) for the cycles from `start` to `end`. */
  begin(inputs, start, end) {
    this.imu.move(start / FREQUENCY_HZ, inputs.accel, inputs.gyro);
    this.analog = inputs.analog;
    this.applyAnalog();
    this.edges = [];
    this.due = 0;
    for (const [name, target] of Object.entries(inputs.counts)) {
      const moved = target - this.counts[name];
      const n = Math.abs(moved);
      for (let k = 0; k < n; k += 1) {
        this.edges.push({ cycle: start + Math.round(((end - start) * (k + 0.5)) / n), name, by: Math.sign(moved) });
      }
    }
    this.edges.sort((x, y) => x.cycle - y.cycle);
  }

  /** The next cycle after `cycle` at which the board changes an input. */
  nextChange(cycle) {
    return this.due < this.edges.length ? Math.max(cycle + 1, this.edges[this.due].cycle) : Infinity;
  }

  /** Apply every encoder edge due by now. */
  advance() {
    const { cycles } = this.chip.cpu;
    while (this.due < this.edges.length && this.edges[this.due].cycle <= cycles) {
      const { name, by } = this.edges[this.due];
      this.counts[name] += by;
      this.show(name);
      this.due += 1;
    }
  }

  level(pin) {
    if (pin === null || pin === 'low') return 0;
    if (pin === 'high') return 1;
    const [letter, index] = split(pin);
    return (this.chip.ports[letter].lastValue >> index) & 1;
  }

  clearDriver() {
    const zero = () => Object.fromEntries([...DRIVER_STATES, 'unlisted'].map((state) => [state, 0]));
    this.driver.cycles = { a: zero(), b: zero() };
  }

  /** Book the time since the last change to the states held through it. */
  settleDriver(cycle) {
    const { driver } = this;
    const held = cycle - driver.since;
    driver.since = cycle;
    if (held <= 0) return;
    for (const channel of ['a', 'b']) {
      driver.cycles[channel][driver.states[channel]] += held;
      if (driver.unlisted[channel]) driver.cycles[channel].unlisted += held;
    }
  }

  driverChanged() {
    this.settleDriver(this.chip.cpu.cycles);
    const { stby, channels } = this.setup.driver;
    const awake = this.level(stby);
    for (const channel of ['a', 'b']) {
      const { in1, in2, pwm } = channels[channel];
      const levels = [this.level(in1), this.level(in2), this.level(pwm)];
      this.driver.states[channel] = driverState(awake, ...levels);
      this.driver.unlisted[channel] = isUnlisted(awake, ...levels);
    }
  }

  /** The share of the time since the last call each channel spent in each state. */
  takeDriver() {
    this.settleDriver(this.chip.cpu.cycles);
    const found = {};
    for (const channel of ['a', 'b']) {
      const cycles = this.driver.cycles[channel];
      const total = DRIVER_STATES.reduce((sum, state) => sum + cycles[state], 0) || 1;
      found[channel] = Object.fromEntries(Object.entries(cycles).map(([state, n]) => [state, n / total]));
    }
    this.clearDriver();
    return found;
  }
}

/** What the Micro's bootloader leaves for the sketch (Caterina.c main() and StartSketch()): the
 * data space as it was but for the key, the flags cleared, the LEDs off (the Micro's receive and
 * transmit LEDs light on a high pin). */
export function startSketch(chip) {
  const { cpu } = chip;
  const { data } = cpu;
  data[REG.MCUSR] = 0;
  data[REG.WDTCSR] = 0;
  chip.watchdog.schedule();
  data[REG.MCUCR] = 0;
  cpu.writeData(REG.PORTC, data[REG.PORTC] & ~0x80);
  cpu.writeData(REG.PORTD, data[REG.PORTD] & ~0x20);
  cpu.writeData(REG.PORTB, data[REG.PORTB] & ~0x01);
}
