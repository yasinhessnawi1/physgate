// An MPU-6050 on the bus: its register file, its sampling, its ranges and its filter.
//
// From InvenSense's register map (RM-MPU-6000A, rev. 4.2) and product specification
// (PS-MPU-6000A, rev. 3.4). The motion comes from the caller once a millisecond, in the chip's
// own axes; what firmware reads of it follows from the registers the firmware wrote:
//
// - it wakes asleep (PWR_MGMT_1 = 0x40) and measures nothing until SLEEP is cleared; the
//   gyroscope then takes 30 ms to start (PS 6.1, typical), in which every output reads 0 here
//   and each read of one is counted;
// - the output rate is 8 kHz with the filter off (DLPF_CFG 0 or 7) and 1 kHz with it on, over
//   1 + SMPLRT_DIV; the accelerometer has no new value more often than each millisecond;
// - the low-pass filter is a running mean over twice its delay (the table under CONFIG), with
//   the caller's motion on the straight line between two of its values: its delay is the
//   table's exactly, and at setting 3 a shake is down by the square root of two at 45 Hz where
//   the table has 44. At the settings with the longest delays it smooths less than the chip, at
//   the shortest more. Where the caller has not given a later value yet, its last one stands;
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
/** The filter's delay in seconds by DLPF_CFG (RM 4.3); 7 is reserved, taken as 0. */
const ACCEL_DELAY_S = [0, 0.002, 0.003, 0.0049, 0.0085, 0.0138, 0.019, 0];
const GYRO_DELAY_S = [0.00098, 0.0019, 0.0028, 0.0048, 0.0083, 0.0134, 0.0186, 0.00098];
/** The temperature output at 25 degC: (25 - 36.53) * 340 (RM 4.18). */
const TEMPERATURE = -3920;
/** Every register written with an effect here, and the bits of each that have one. */
const MODELLED = { [SMPLRT_DIV]: 0xff, [CONFIG]: 0x07, [GYRO_CONFIG]: 0x18, [ACCEL_CONFIG]: 0x18, [PWR_MGMT_1]: 0xc7 };
/** The motion kept, in the caller's steps: longer than the longest delay and sample period. */
const HISTORY = 512;

const hex = (register) => `0x${register.toString(16).padStart(2, '0').toUpperCase()}`;

export class MPU6050 {
  /**
   * @param {{onUnmodelled?: Function}} observers told of a register used that has no effect here
   */
  constructor({ onUnmodelled = () => {} } = {}) {
    this.onUnmodelled = onUnmodelled;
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

  /** The filtered motion at `t`: the mean from twice `delay` before it until it. */
  filtered(t, delay, which) {
    if (!delay) return this.at(t, which);
    const from = t - 2 * delay;
    const instants = [from, ...this.history.map((one) => one.t).filter((one) => one > from && one < t), t];
    const values = instants.map((one) => this.at(one, which));
    return values[0].map((_, axis) => {
      let sum = 0;
      for (let i = 1; i < instants.length; i += 1) {
        sum += ((instants[i] - instants[i - 1]) * (values[i][axis] + values[i - 1][axis])) / 2;
      }
      return sum / (2 * delay);
    });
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
    if (value & ~modelled) this.onUnmodelled(`mpu6050:${hex(register)}`);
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
    const rate = (filter === 0 || filter === 7 ? 8000 : 1000) / (1 + this.registers[SMPLRT_DIV]);
    const accelRate = Math.min(rate, 1000);
    const instant = (hz) => this.awakeSince + Math.floor((t - this.awakeSince) * hz + 1e-6) / hz;
    this.lastGyroReady = instant(rate);
    const accel = this.filtered(instant(accelRate), ACCEL_DELAY_S[filter], 'accel');
    const gyro = this.filtered(this.lastGyroReady, GYRO_DELAY_S[filter], 'gyro');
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
