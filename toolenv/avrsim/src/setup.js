// The setup of a stepped run: which board, what is wired to which pin, what to report.
//
// It is data and is refused whole when any of it is wrong, as a scenario is (scenario.js). The
// wiring comes from the design's own netlist, never from the firmware: a pin the firmware thinks
// it has elsewhere is then a fault the run shows.

import { SHAPES } from './mpu6050.js';
import { ScenarioError } from './scenario.js';

export const SETUP_VERSION = 1;
export const MAX_SETUP_BYTES = 1 << 16;
/** The ATmega32U4 pins an Arduino Micro brings out to its headers (Arduino's variants/micro and
 * variants/leonardo pins_arduino.h, and the board's pinout for the SPI header's four). */
const BROUGHT_OUT = new Set([
  'PB0', 'PB1', 'PB2', 'PB3', 'PB4', 'PB5', 'PB6', 'PB7', 'PC6', 'PC7', 'PD0', 'PD1', 'PD2', 'PD3', 'PD4', 'PD6',
  'PD7', 'PE6', 'PF0', 'PF1', 'PF4', 'PF5', 'PF6', 'PF7',
]); // prettier-ignore
/** The single-ended analog inputs of port F, by pin: the ADC's channel. */
export const ANALOG_CHANNELS = Object.freeze({ PF0: 0, PF1: 1, PF4: 4, PF5: 5, PF6: 6, PF7: 7 });
const TYPES = Object.freeze({ int8: 1, uint8: 1, int16: 2, uint16: 2, int32: 4, uint32: 4 });
const NAME = /^[a-z][a-z0-9_]{0,31}$/;
const SYMBOL = /^[A-Za-z_.$][A-Za-z0-9_.$]{0,199}$/;
const MAX_NAMED = 8;
const MAX_WATCHED = 32;

const refuse = (where, why) => {
  throw new ScenarioError(where, why);
};

function only(value, where, required, optional = []) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) refuse(where, 'it is not an object');
  for (const key of Object.keys(value)) {
    if (!required.includes(key) && !optional.includes(key)) refuse(`${where}.${key}`, 'the field is unknown');
  }
  for (const key of required) if (!Object.hasOwn(value, key)) refuse(`${where}.${key}`, 'the field is required');
}

function named(value, where) {
  only(value, where, [], Object.keys(value ?? {}));
  const names = Object.keys(value);
  if (names.length > MAX_NAMED) refuse(where, `it holds more than ${MAX_NAMED} entries`);
  for (const name of names) if (!NAME.test(name)) refuse(where, `the name ${JSON.stringify(name)} is not a plain one`);
  return names;
}

/** The setup in `text`, checked whole. */
export function readSetup(text) {
  let raw;
  try {
    raw = JSON.parse(text);
  } catch {
    refuse('setup', 'it is not JSON');
  }
  only(raw, 'setup', ['avrsim_step', 'board', 'imu', 'driver', 'encoders', 'analog'], [
    'watch', 'sram_seed', 'watchdog_oscillator_hz']); // prettier-ignore
  if (raw.avrsim_step !== SETUP_VERSION) refuse('setup.avrsim_step', `it is not ${SETUP_VERSION}`);
  if (raw.board !== 'arduino_micro') refuse('setup.board', 'it is not arduino_micro');
  const used = new Map();
  // A pin of the chip, or null where nothing is wired there; no pin serves two of the parts.
  const pin = (value, where) => {
    if (value === null) return null;
    if (!BROUGHT_OUT.has(value)) refuse(where, "it is not a pin on the board's headers (or null)");
    if (used.has(value)) refuse(where, `${value} is wired to ${used.get(value)} already`);
    used.set(value, where);
    return value;
  };
  only(raw.imu, 'setup.imu', ['device', 'scl', 'sda'], ['filter']);
  if (raw.imu.device !== 'mpu6050') refuse('setup.imu.device', 'it is not mpu6050');
  const filter = raw.imu.filter ?? SHAPES[0];
  if (!SHAPES.includes(filter)) refuse('setup.imu.filter', `it is not one of ${SHAPES.join(', ')}`);
  const imu = {
    device: 'mpu6050', scl: pin(raw.imu.scl, 'setup.imu.scl'), sda: pin(raw.imu.sda, 'setup.imu.sda'), filter,
  }; // prettier-ignore

  only(raw.driver, 'setup.driver', ['device', 'stby', 'channels']);
  if (raw.driver.device !== 'tb6612fng') refuse('setup.driver.device', 'it is not tb6612fng');
  // An input tied to a supply is "high" or "low"; one left open reads low (its own pull-down).
  const input = (value, where) => (value === 'high' || value === 'low' ? value : pin(value, where));
  const driver = { device: 'tb6612fng', stby: input(raw.driver.stby, 'setup.driver.stby'), channels: {} };
  only(raw.driver.channels, 'setup.driver.channels', ['a', 'b']);
  for (const channel of ['a', 'b']) {
    const where = `setup.driver.channels.${channel}`;
    const given = raw.driver.channels[channel];
    only(given, where, ['in1', 'in2', 'pwm']);
    driver.channels[channel] = {};
    for (const name of ['in1', 'in2', 'pwm']) driver.channels[channel][name] = input(given[name], `${where}.${name}`);
  }
  const encoders = {};
  for (const name of named(raw.encoders, 'setup.encoders')) {
    const where = `setup.encoders.${name}`;
    only(raw.encoders[name], where, ['a', 'b']);
    encoders[name] = { a: pin(raw.encoders[name].a, `${where}.a`), b: pin(raw.encoders[name].b, `${where}.b`) };
  }
  const analog = {};
  for (const name of named(raw.analog, 'setup.analog')) {
    const where = `setup.analog.${name}`;
    const at = pin(raw.analog[name], where);
    if (at === null || !(at in ANALOG_CHANNELS)) refuse(where, 'it is not an analog input of port F');
    analog[name] = at;
  }
  const watched = raw.watch ?? [];
  if (!Array.isArray(watched)) refuse('setup.watch', 'it is not a list');
  if (watched.length > MAX_WATCHED) refuse('setup.watch', `it holds more than ${MAX_WATCHED} entries`);
  const watch = watched.map((item, i) => {
    const where = `setup.watch[${i}]`;
    only(item, where, ['symbol', 'type']);
    if (typeof item.symbol !== 'string' || !SYMBOL.test(item.symbol)) refuse(`${where}.symbol`, 'it is not a symbol name');
    if (!Object.hasOwn(TYPES, item.type)) refuse(`${where}.type`, `it is not one of ${Object.keys(TYPES).join(', ')}`);
    if (watched.slice(0, i).some((other) => other.symbol === item.symbol)) refuse(`${where}.symbol`, 'it is watched twice');
    return { symbol: item.symbol, type: item.type, size: TYPES[item.type] };
  });
  // The scenario reader bounds the chip's own two settings.
  const chip = {};
  for (const name of ['sram_seed', 'watchdog_oscillator_hz']) if (name in raw) chip[name] = raw[name];
  return { board: raw.board, imu, driver, encoders, analog, watch, chip };
}

const MAX_ACCEL_G = 1000;
const MAX_RATE_DPS = 1e6;
/** The most counts an encoder may move in one step: beyond it edges would be closer than the
 * shortest interrupt can serve, which no gearmotor's encoder reaches. */
export const MAX_COUNTS_PER_STEP = 200;

/** One step's inputs, checked whole against the setup and the encoders' present counts. */
export function readStep(text, setup, counts) {
  let raw;
  try {
    raw = JSON.parse(text);
  } catch {
    refuse('step', 'it is not JSON');
  }
  only(raw, 'step', ['accel_g', 'gyro_dps', 'counts', 'analog_v']);
  const number = (value, where, min, max) => {
    if (typeof value !== 'number' || !Number.isFinite(value)) refuse(where, 'it is not a finite number');
    if (value < min || value > max) refuse(where, `it is not between ${min} and ${max}`);
    return value;
  };
  const axes = (value, where, bound) => {
    if (!Array.isArray(value) || value.length !== 3) refuse(where, 'it is not three axes');
    return value.map((v, i) => number(v, `${where}[${i}]`, -bound, bound));
  };
  const accel = axes(raw.accel_g, 'step.accel_g', MAX_ACCEL_G);
  const gyro = axes(raw.gyro_dps, 'step.gyro_dps', MAX_RATE_DPS);
  only(raw.counts, 'step.counts', Object.keys(setup.encoders));
  for (const [name, value] of Object.entries(raw.counts)) {
    const where = `step.counts.${name}`;
    number(value, where, -2147483648, 2147483647);
    if (!Number.isInteger(value)) refuse(where, 'it is not an integer');
    if (Math.abs(value - counts[name]) > MAX_COUNTS_PER_STEP) {
      refuse(where, `it moves more than ${MAX_COUNTS_PER_STEP} counts in one step`);
    }
  }
  only(raw.analog_v, 'step.analog_v', Object.keys(setup.analog));
  for (const [name, value] of Object.entries(raw.analog_v)) number(value, `step.analog_v.${name}`, 0, 5.5);
  return { accel, gyro, counts: raw.counts, analog: raw.analog_v };
}
