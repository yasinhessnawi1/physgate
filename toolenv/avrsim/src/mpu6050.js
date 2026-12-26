// An MPU-6050 on the bus: its register file, its sampling, its ranges and its filter.
//
// From InvenSense's register map (RM-MPU-6000A, rev. 4.2) and product specification
// (PS-MPU-6000A, rev. 3.4). The motion comes from the caller once a millisecond, in the chip's
// own axes; what firmware reads of it follows from the registers the firmware wrote:
//
// - it wakes asleep (PWR_MGMT_1 = 0x40) and measures nothing until SLEEP is cleared; the
//   gyroscope then takes 30 ms to start (PS 6.1, typical), in which every output reads 0 here
//   and each read of one is counted;
// - the output rate is 1 kHz with the filter on, over 1 + SMPLRT_DIV (its 8 kHz with the filter
//   off is not reached: see below);
// - the low-pass filter has the bandwidth and the delay of the table under CONFIG, both, at
//   settings 1 to 4. The maker gives those two figures and not the filter's shape, so there are
//   two shapes to choose from: one pole at the bandwidth and a plain delay for the rest, or two
//   real poles and the least plain delay. A result that differs between them rests on neither.
//   At the bandwidth a shake comes out within 3 % of the size it should have;
// - at settings 0, 5 and 6 the table's delay is shorter than that of one pole at its bandwidth
//   (at 0, for the acceleration, it is none at all), which neither shape can have, and 7 is
//   reserved: reading an output there ends the run's evidence;
// - a value past the full scale, after the filter, reads the end of the range; a burst read is
//   of one sample (RM 4.17: the registers a read sees do not change during it).
//
// The sensor is otherwise exact: its zero levels, noise and scale errors are the caller's to add.
// A register this model gives no effect is stored, read back and reported.

export const MPU6050_ADDRESS = 0x68;
const WHO_AM_I = 0x75;
const SMPLRT_DIV = 0x19;
const CONFIG = 0x1a;
const GYRO_CONFIG = 0x1b;
const ACCEL_CONFIG = 0x1c;
const OUTPUTS = 0x3b;
const OUTPUTS_END = 0x48;
const PWR_MGMT_1 = 0x6b;
const SLEEP = 0x40;
const DEVICE_RESET = 0x80;
export const GYRO_START_S = 0.03;
/** Counts per g and per deg/s at each full scale (RM 4.17 and 4.19). */
const ACCEL_LSB_PER_G = [16384, 8192, 4096, 2048];
const GYRO_LSB_PER_DPS = [131, 65.5, 32.8, 16.4];
/** The filter's bandwidth in Hz and delay in seconds by DLPF_CFG (RM 4.3). */
export const FILTERS = Object.freeze({
  accel: [[260, 0], [184, 0.002], [94, 0.003], [44, 0.0049], [21, 0.0085], [10, 0.0138], [5, 0.019], null],
  gyro: [[256, 0.00098], [188, 0.0019], [98, 0.0028], [42, 0.0048], [20, 0.0083], [10, 0.0134], [5, 0.0186], null],
}); // prettier-ignore
export const SHAPES = Object.freeze(['one pole', 'two poles']);
/** The caller gives the motion this often, and it goes in a straight line between. */
const CALLER_STEP_S = 0.001;
/** Past this many of its time constants a pole has forgotten what it was given. */
const FORGOTTEN = 16;
/** The temperature output at 25 degC: (25 - 36.53) * 340 (RM 4.18). */
const TEMPERATURE = -3920;
/** Every register written with an effect here, and the bits of each that have one. */
const MODELLED = { [SMPLRT_DIV]: 0xff, [CONFIG]: 0x07, [GYRO_CONFIG]: 0x18, [ACCEL_CONFIG]: 0x18, [PWR_MGMT_1]: 0xc7 };
/** The motion kept, in the caller's steps: longer than the longest delay and sample period. */
const HISTORY = 512;

/**
 * A filter of `shape` with `bandwidth` (Hz, 3 dB down) and `delay` (s, of a slow motion): the time
 * constants of its poles and the plain delay left over. Null where the shape cannot have both.
 *
 * The straight lines between the caller's values smooth a fast motion already, by the square of
 * sin(x)/x with x = pi f 1 ms; the poles do what is left to do at the bandwidth.
 */
export function lowPass(shape, [bandwidth, delay]) {
  const w = 2 * Math.PI * bandwidth;
  const x = (w * CALLER_STEP_S) / 2;
  const lines = (Math.sin(x) / x) ** 2;
  // The poles are to make the product of (1 + (w tau)^2) this at the bandwidth.
  const wanted = 2 * lines * lines;
  if (shape === 'one pole') {
    const one = Math.sqrt(wanted - 1);
    return delay * w < one ? null : { poles: [one / w], rest: delay - one / w };
  }
  // Two real poles, their sum a delay: alike where the table's delay leaves room for it (kept
  // apart by a hair), else as far apart as makes their sum the table's.
  const sum = Math.min(delay * w, 2 * Math.sqrt(Math.sqrt(wanted) - 1) * (1 - 1e-6));
  if (sum * sum < wanted - 1) return null;
  const product = 1 - Math.sqrt(wanted - sum * sum);
  const apart = Math.sqrt(sum * sum - 4 * product);
  return { poles: [(sum + apart) / 2 / w, (sum - apart) / 2 / w], rest: delay - sum / w };
}

const hex = (register) => `0x${register.toString(16).padStart(2, '0').toUpperCase()}`;

export class MPU6050 {
  /**
   * @param {{onUnmodelled?: Function, onEvidenceEnd?: Function}} observers told of a register used
   *   that has no effect here, and of an output read that the model has no value for
   * @param {string} shape the filter's (SHAPES)
   */
  constructor({ onUnmodelled = () => {}, onEvidenceEnd = () => {} } = {}, shape = SHAPES[0]) {
    this.onUnmodelled = onUnmodelled;
    this.onEvidenceEnd = onEvidenceEnd;
    this.filters = Object.fromEntries(
      Object.entries(FILTERS).map(([which, settings]) => [which, settings.map((one) => one && lowPass(shape, one))]),
    );
    this.history = [];
    this.counts = { bursts: 0, reads_before_start: 0, saturated: 0 };
    this.lastGyroReady = null;
    this.pointer = 0;
    this.addressing = false;
    this.latched = null;
    this.reset(0);
  }

  reset(t) {
    this.registers = new Uint8Array(128);
    this.registers[PWR_MGMT_1] = SLEEP;
    this.registers[WHO_AM_I] = MPU6050_ADDRESS;
    this.awakeSince = null;
    this.resetAt = t;
  }

  /** The motion from `t` on: acceleration in g and rate in deg/s, on the chip's axes. */
  move(t, accel, gyro) {
    this.history.push({ t, accel, gyro });
    if (this.history.length > HISTORY) this.history.shift();
  }

  at(t, which) {
    const { history } = this;
    if (!history.length) return [0, 0, 0];
    let i = history.length - 1;
    while (i > 0 && history[i].t > t) i -= 1;
    const from = history[i];
    const to = history[i + 1];
    if (!to || t <= from.t) return from[which];
    const part = (t - from.t) / (to.t - from.t);
    return from[which].map((value, axis) => value + part * (to[which][axis] - value));
  }

  /** What a pole of time constant `tau` holds at `t`, given the motion in straight lines. */
  pole(t, tau, which) {
    const { history } = this;
    let first = history.length - 1;
    while (first > 0 && history[first].t > t - FORGOTTEN * tau) first -= 1;
    if (first < 0) return [0, 0, 0];
    let since = history[first].t;
    let given = history[first][which];
    let held = given;
    for (let i = first + 1; since < t; i += 1) {
      const until = i < history.length ? Math.min(history[i].t, t) : t;
      const now = this.at(until, which);
      const span = until - since;
      const kept = Math.exp(-span / tau);
      held = held.map((value, axis) => {
        const lag = ((now[axis] - given[axis]) / span) * tau;
        return now[axis] - lag + (value - given[axis] + lag) * kept;
      });
      since = until;
      given = now;
    }
    return held;
  }

  /** The filtered motion at `t`. */
  filtered(t, { poles, rest }, which) {
    const [first, second] = poles.map((tau) => this.pole(t - rest, tau, which));
    if (!second) return first;
    // Two poles in a row are the difference of the two alone, each by its share.
    const [a, b] = poles;
    return first.map((value, axis) => (a * value - b * second[axis]) / (a - b));
  }

  acknowledges() {
    return true;
  }

  begin(write) {
    this.addressing = write;
    this.latched = null;
  }

  write(value, t) {
    if (this.addressing) {
      this.pointer = value & 0x7f;
      this.addressing = false;
      return true;
    }
    const register = this.pointer;
    this.pointer = (this.pointer + 1) & 0x7f;
    if (register === PWR_MGMT_1 && value & DEVICE_RESET) {
      this.reset(t);
      return true;
    }
    const modelled = MODELLED[register] ?? 0;
    // Below SMPLRT_DIV lie the offsets and trims, which the maker sets: there a zero is a change too.
    if (value & ~modelled || register < SMPLRT_DIV) this.onUnmodelled(`mpu6050:${hex(register)}`);
    if (register === WHO_AM_I || (register >= OUTPUTS && register <= OUTPUTS_END)) return true; // read only
    this.registers[register] = value;
    if (register === PWR_MGMT_1) {
      if (value & SLEEP) this.awakeSince = null;
      else this.awakeSince ??= t;
    }
    return true;
  }

  read(t) {
    const register = this.pointer;
    this.pointer = (this.pointer + 1) & 0x7f;
    if (register >= OUTPUTS && register <= OUTPUTS_END) {
      this.latched ??= this.sample(t);
      return this.latched[register - OUTPUTS];
    }
    if (!(register in MODELLED) && register !== WHO_AM_I) this.onUnmodelled(`mpu6050:${hex(register)}`);
    return this.registers[register];
  }

  /** The fourteen output bytes as they stand at `t`. */
  sample(t) {
    this.counts.bursts += 1;
    const bytes = new Uint8Array(OUTPUTS_END - OUTPUTS + 1);
    if (this.awakeSince === null || t < this.awakeSince + GYRO_START_S) {
      this.counts.reads_before_start += 1;
      return bytes;
    }
    const filter = this.registers[CONFIG] & 0x07;
    const [accelFilter, gyroFilter] = [this.filters.accel[filter], this.filters.gyro[filter]];
    if (!accelFilter || !gyroFilter) {
      this.onEvidenceEnd('mpu6050_filter', { why: `the sensor's filter setting ${filter} is not modelled` });
      return bytes;
    }
    const rate = 1000 / (1 + this.registers[SMPLRT_DIV]);
    const instant = (hz) => this.awakeSince + Math.floor((t - this.awakeSince) * hz + 1e-6) / hz;
    this.lastGyroReady = instant(rate);
    const accel = this.filtered(this.lastGyroReady, accelFilter, 'accel');
    const gyro = this.filtered(this.lastGyroReady, gyroFilter, 'gyro');
    const accelScale = ACCEL_LSB_PER_G[(this.registers[ACCEL_CONFIG] >> 3) & 3];
    const gyroScale = GYRO_LSB_PER_DPS[(this.registers[GYRO_CONFIG] >> 3) & 3];
    const values = [...accel.map((g) => g * accelScale), TEMPERATURE, ...gyro.map((dps) => dps * gyroScale)];
    values.forEach((value, i) => {
      const count = Math.max(-32768, Math.min(32767, Math.round(value)));
      if (count !== Math.round(value)) this.counts.saturated += 1;
      bytes[2 * i] = (count >> 8) & 0xff;
      bytes[2 * i + 1] = count & 0xff;
    });
    return bytes;
  }
}
