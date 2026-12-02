/**
 * Which glossary line explains a quantity or a part, from its recorded name: the control,
 * firmware and electronics words a mechanical engineer meets on the design's values. A screen
 * wraps the plain label in the glossary's hover with it; a name no rule knows has no line, and
 * its label is shown alone.
 */
import type { TermKey } from "../design/components/help/glossary";

/** Each rule: a recorded name's shape, and the glossary line that explains it. */
const QUANTITY_TERMS: readonly (readonly [RegExp, TermKey])[] = [
  [/^(gain|phase)_margin/, "stability-margins"],
  [/crossover_frequency$/, "crossover"],
  [/^delay_margin$/, "delay-margin"],
  [/^duty/, "duty"],
  [/^counts_per_/, "encoder"],
  [/^output_data_rate$/, "imu"],
  [/^update_rate$/, "update-rate"],
  [/stall_(current|torque)/, "stall-current"],
  [/^no_load_speed/, "no-load-speed"],
  [/^back_emf/, "back-emf"],
  [/^armature_inductance/, "armature-inductance"],
  [/^k_(tilt|wheel|speed)/, "feedback-gain"],
  [/^i2c_/, "i2c"],
];

/** The glossary line for a quantity's recorded name (``gain_margin_lower``), if one explains it. */
export function termForQuantity(name: string): TermKey | null {
  return QUANTITY_TERMS.find(([shape]) => shape.test(name))?.[1] ?? null;
}

const NODE_TERMS: readonly (readonly [RegExp, TermKey])[] = [
  [/(^|\.)bypass_capacitor$/, "bypass-capacitor"],
  [/(^|\.)gearmotor$/, "gearmotor"],
  [/^control\.controller$/, "control-loop"],
  [/^firmware\./, "firmware"],
  [/^sizing\./, "sizing"],
];

/** The glossary line for a part's recorded id (``electrical.bypass_capacitor``), if one explains it. */
export function termForNode(id: string): TermKey | null {
  return NODE_TERMS.find(([shape]) => shape.test(id))?.[1] ?? null;
}
