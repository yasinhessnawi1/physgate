/**
 * A quantity is a value and its unit, always together. There is no way to hand a component a
 * bare number: the type has no such form, and the runtime check refuses one that arrives cast
 * through `unknown` from a record.
 *
 * A value is a number, or a decimal numeral exactly as the record wrote it (costs are recorded
 * as exact decimals, and turning one into a float would change the figure shown).
 */
export interface Quantity {
  readonly value: number | string;
  readonly unit: string;
}

/** Raised for anything that is not a value-and-unit pair: the UI never strips a unit. */
export class BareNumberError extends Error {
  constructor(received: unknown) {
    super(
      `a quantity is a value and its unit, never a bare number: received ${JSON.stringify(received)}`,
    );
    this.name = "BareNumberError";
  }
}

const DECIMAL = /^-?(0|[1-9][0-9]*)(\.[0-9]+)?$/;

/** ``candidate`` if it is a value-and-unit pair; otherwise refuse it. */
export function requireQuantity(candidate: unknown): Quantity {
  if (typeof candidate !== "object" || candidate === null) throw new BareNumberError(candidate);
  const { value, unit } = candidate as { value?: unknown; unit?: unknown };
  const isNumber = typeof value === "number" && Number.isFinite(value);
  const isDecimal = typeof value === "string" && DECIMAL.test(value);
  if (!(isNumber || isDecimal) || typeof unit !== "string" || unit.trim() === "") {
    throw new BareNumberError(candidate);
  }
  return { value, unit };
}

const SUPERSCRIPT: Readonly<Record<string, string>> = {
  "-": "⁻",
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
};

/**
 * A unit as an engineer writes it: a power as a superscript and a product as a centred dot, so
 * ``kg*m**2`` reads kg·m². The unit is the same unit; only its spelling changes.
 */
export function unitSymbol(unit: string): string {
  return unit
    .replace(/\*\*(-?[0-9]+)/g, (_, power: string) =>
      power.replace(/[-0-9]/g, (c) => SUPERSCRIPT[c] ?? c),
    )
    .replace(/\*/g, "·")
    .replace(/^um$/, "µm");
}

/** The unit as shown: a dimensionless quantity says so rather than showing nothing. */
export function unitLabel(unit: string): string {
  return unit === "1" || unit === "dimensionless" ? "dimensionless" : unitSymbol(unit);
}

/**
 * The value as recorded, never rounded here: precision belongs to the record, not the view. A
 * negative zero keeps its sign, which ``String`` drops.
 */
export function valueLabel(value: number | string): string {
  if (typeof value === "string") return value;
  return Object.is(value, -0) ? "-0" : String(value);
}

/** Units an SI prefix may scale: plain base and derived units, never a compound or a currency. */
const PREFIXABLE = new Set([
  "s",
  "m",
  "A",
  "V",
  "W",
  "F",
  "H",
  "Hz",
  "N",
  "J",
  "Pa",
  "C",
  "T",
  "Ω",
  "ohm",
]);

const PREFIXES: Readonly<Record<number, string>> = {
  [-12]: "p",
  [-9]: "n",
  [-6]: "µ",
  [-3]: "m",
  0: "",
  3: "k",
  6: "M",
  9: "G",
};

/** ``n`` to three significant figures, never cutting an integer part, without an exponent. */
function threeFigures(raw: number): string {
  if (raw === 0) return "0";
  // Round first, so 0.9997 reads 1.00 rather than 1.000; a large figure keeps every integer digit.
  const n = Math.abs(raw) < 1000 ? Number(raw.toPrecision(3)) : raw;
  const magnitude = Math.floor(Math.log10(Math.abs(n)));
  const places = Math.max(0, 2 - magnitude);
  // A figure smaller than a thousandth with no prefix to carry it keeps its exponent form.
  if (places > 6) return n.toPrecision(3);
  return n.toFixed(places);
}

/** A unit a figure is shown in, and what one recorded unit is in it. */
export interface Scale {
  /** The shown unit, as written. */
  readonly unit: string;
  /** The recorded value is multiplied by this to read in ``unit``. */
  readonly factor: number;
}

/**
 * The units a mechanical engineer reads a part's figures in, for each recorded SI unit, from the
 * largest down: a figure takes the first whose size it reaches (a small part's mass in grams, its
 * lengths in millimetres, its inertia in g·mm², its volume in cm³).
 */
const ENGINEERING: Readonly<Record<string, readonly (readonly [number, Scale])[]>> = {
  kg: [
    [1, { unit: "kg", factor: 1 }],
    [1e-3, { unit: "g", factor: 1e3 }],
    [0, { unit: "mg", factor: 1e6 }],
  ],
  m: [
    [1, { unit: "m", factor: 1 }],
    [1e-6, { unit: "mm", factor: 1e3 }],
    [0, { unit: "µm", factor: 1e6 }],
  ],
  "m**2": [
    [1, { unit: "m²", factor: 1 }],
    [0, { unit: "mm²", factor: 1e6 }],
  ],
  "m**3": [
    [1, { unit: "m³", factor: 1 }],
    [1e-6, { unit: "cm³", factor: 1e6 }],
    [0, { unit: "mm³", factor: 1e9 }],
  ],
  "kg*m**2": [
    [1, { unit: "kg·m²", factor: 1 }],
    [1e-3, { unit: "kg·mm²", factor: 1e6 }],
    [0, { unit: "g·mm²", factor: 1e9 }],
  ],
  byte: [
    [1e6, { unit: "MB", factor: 1e-6 }],
    [1e3, { unit: "kB", factor: 1e-3 }],
    [0, { unit: "byte", factor: 1 }],
  ],
};

/**
 * The unit a set of figures of one quantity is shown in, chosen by the largest of them, so a
 * vector or a matrix reads in one unit. ``null`` for a unit with no engineering form, or no
 * finite figure.
 */
export function engineeringScale(values: readonly number[], unit: string): Scale | null {
  const steps = ENGINEERING[unit.replace(/\s+/g, "")];
  if (steps === undefined) return null;
  const finite = values.filter((v) => Number.isFinite(v));
  if (finite.length === 0) return null;
  const largest = Math.max(...finite.map((v) => Math.abs(v)));
  for (const [from, scale] of steps) if (largest >= from) return scale;
  return null;
}

/**
 * A figure below this share of the largest of its set is shown as 0: in a part's inertia the
 * products of inertia of a symmetric part come out of the solver as 1e-25 next to 1e-7, which is
 * the arithmetic's noise and not a quantity. The exact figure stays one hover away.
 */
const NOISE = 1e-9;

/** ``value`` in ``scale``, to three significant figures; 0 where it is noise beside ``largest``. */
export function scaledLabel(
  value: number,
  scale: Scale,
  largest: number = Math.abs(value),
): { readonly value: string; readonly unit: string } {
  if (value === 0 || Math.abs(value) < largest * NOISE) return { value: "0", unit: scale.unit };
  return { value: threeFigures(value * scale.factor), unit: scale.unit };
}

/**
 * A figure to read at a glance, for a screen that asks for it: three significant figures, in the
 * unit an engineer reads it in (0.003937 kg reads 3.94 g, 1.59e-7 kg·m² reads 159 g·mm²), or with
 * an SI prefix where the unit is a plain SI unit (0.00022 F reads 220 µF). It is opt-in: a
 * quantity is shown as recorded unless its screen asks for this, and the caller keeps the exact
 * value for the hover. A value the record wrote as a decimal numeral (a cost) is not touched:
 * ``null``, as for a value that is not a finite number.
 */
export function readableLabel(
  value: number | string,
  unit: string,
): { readonly value: string; readonly unit: string } | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (value === 0) return { value: valueLabel(value), unit: unitLabel(unit) };
  const scale = engineeringScale([value], unit);
  if (scale !== null) return scaledLabel(value, scale);
  if (!PREFIXABLE.has(unit)) return { value: threeFigures(value), unit: unitLabel(unit) };
  const power = Math.min(9, Math.max(-12, Math.floor(Math.log10(Math.abs(value)) / 3) * 3));
  let scaled = value / 10 ** power;
  let step = power;
  // Rounding 999.6 to three figures makes 1000: carry it into the next prefix.
  if (Math.abs(Number(scaled.toPrecision(3))) >= 1000 && step < 9) {
    step += 3;
    scaled = value / 10 ** step;
  }
  return { value: threeFigures(scaled), unit: `${PREFIXES[step] ?? ""}${unit}` };
}

/**
 * The value to ``decimals`` places, for a figure a person reads in money. The caller keeps the
 * exact value for the hover. ``null`` when the value is not a finite number.
 */
export function roundedLabel(value: number | string, decimals: number): string | null {
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n.toFixed(decimals) : null;
}
