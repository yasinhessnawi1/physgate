// The TB6612FNG motor driver's logic, from its inputs' levels to what a channel does to its motor
// (Toshiba's datasheet, "H-SW Control Function"):
//
//   STBY low                              standby: both outputs off
//   IN1 high, IN2 low, PWM high           forward: O1 high, O2 low (its CW)
//   IN1 low, IN2 high, PWM high           reverse: O1 low, O2 high (its CCW)
//   both high, or one high with PWM low   brake: both outputs low (its Short brake)
//   both low, PWM high                    off: both outputs off (its Stop)
//   both low, PWM low                     not in the table: taken as off, and counted apart

export const DRIVER_STATES = Object.freeze(['forward', 'reverse', 'brake', 'off', 'standby']);

/** The state of one channel. */
export function driverState(stby, in1, in2, pwm) {
  if (!stby) return 'standby';
  if (!in1 && !in2) return 'off';
  if ((in1 && in2) || !pwm) return 'brake';
  return in1 ? 'forward' : 'reverse';
}

/** Whether the datasheet's table has no row for these levels. */
export const isUnlisted = (stby, in1, in2, pwm) => !!stby && !in1 && !in2 && !pwm;
