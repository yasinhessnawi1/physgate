/**
 * The colours of real things: a circuit board, a steel screw, a rubber tyre, a red wire. They are
 * no part of the interface's palette and never change with its theme, so they are held here as
 * numbers, once, for the 3D view and for the wiring's drawings.
 */
import type { WireColour } from "../api/buildGuide";
import type { Theme } from "../design/tokens";

export interface Finish {
  readonly colour: number;
  readonly metal: number;
  readonly rough: number;
}

const f = (colour: number, metal: number, rough: number): Finish => ({ colour, metal, rough });

export const FINISHES = {
  aluminium: f(0xc9ced6, 0.85, 0.38),
  ash: f(0x6c7280, 0, 0.95),
  plastic: f(0x17181c, 0, 0.55),
  boardBlack: f(0x14161b, 0.05, 0.42),
  boardBrown: f(0x9c7a4b, 0, 0.7),
  boardGreen: f(0x11603a, 0.05, 0.42),
  boardTeal: f(0x007f8c, 0.05, 0.42),
  brass: f(0xc79a45, 0.85, 0.35),
  chip: f(0x1c1d21, 0, 0.6),
  copper: f(0xb87333, 0.8, 0.4),
  darkSteel: f(0x4a4e57, 0.8, 0.42),
  foam: f(0x33363e, 0, 1),
  gilt: f(0xe2b34f, 0.9, 0.3),
  lamp: f(0x1f9d55, 0, 0.5),
  hole: f(0x07080a, 0, 0.9),
  lens: f(0x3a1626, 0.1, 0.12),
  nylon: f(0x2d6fd2, 0, 0.5),
  pla: f(0xf1f3f7, 0, 0.58),
  resistorBlue: f(0x6fb3d9, 0, 0.5),
  rubber: f(0x1b1b1d, 0, 0.88),
  shrink: f(0x1d3f94, 0, 0.35),
  silk: f(0xf4f6f8, 0, 0.7),
  steel: f(0xaeb4be, 0.9, 0.3),
  ceramic: f(0xc7a16b, 0, 0.6),
  tape: f(0x7d828c, 0, 0.9),
  tin: f(0xd5d9de, 0.9, 0.35),
  nylonPale: f(0xeceef0, 0, 0.5),
  xt60: f(0xf2b51d, 0, 0.45),
  wireBlack: f(0x1d1f24, 0, 0.5),
  wireBlue: f(0x2467d6, 0, 0.5),
  wireGreen: f(0x1f9450, 0, 0.5),
  wireGrey: f(0x8a909c, 0, 0.5),
  wireOrange: f(0xf07c12, 0, 0.5),
  wirePurple: f(0x8648cf, 0, 0.5),
  wireRed: f(0xd42a2a, 0, 0.5),
  wireWhite: f(0xf0f1f3, 0, 0.5),
  wireYellow: f(0xe9bd18, 0, 0.5),
} as const satisfies Readonly<Record<string, Finish>>;
export type FinishName = keyof typeof FINISHES;

export const WIRES: Readonly<Record<WireColour, FinishName>> = {
  black_wire: "wireBlack",
  blue_wire: "wireBlue",
  green_wire: "wireGreen",
  grey_wire: "wireGrey",
  orange_wire: "wireOrange",
  purple_wire: "wirePurple",
  red_wire: "wireRed",
  white_wire: "wireWhite",
  yellow_wire: "wireYellow",
};

/** The colour a part has while it is new in its step. */
export const NEW_PART = 0xff6a1a;
/** The line round a face of a printed part. */
export const EDGE = 0x3b4a63;

/** What parts are shown against: light enough for black ones and dark enough for white ones. */
export const GROUND: Readonly<Record<Theme, number>> = { light: 0xd6dee9, dark: 0x354255 };

/** A number as a colour a drawing surface or an SVG takes. */
export function css(colour: number): string {
  return `#${colour.toString(16).padStart(6, "0")}`;
}

/** A wire's colour, for the wiring's drawings. */
export function wireCss(colour: WireColour): string {
  return css(FINISHES[WIRES[colour]].colour);
}
