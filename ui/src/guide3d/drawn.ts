/**
 * The bought parts as the app draws them, from the dimensions their makers publish: the shape
 * people hold in their hands, in its real colours, with its chips, holes, pins and plugs. Shown
 * wherever the maker's own 3D model has not been added, and labelled so.
 *
 * Each is drawn in its part's own frame, the frame the guide's own space for it is given in, so a
 * drawing and a maker's model stand in the same place. Millimetres, z up.
 */
import { BufferGeometry, Float32BufferAttribute, RingGeometry, Shape, TorusGeometry } from "three";

import type { Drawing, Vec3 } from "../api/buildGuide";
import { type Hole, Kit, outline, type Piece, rounded, threaded } from "./kit";
import type { FinishName } from "./materials";

/** What a resistor's rings are coloured, by the digit each says. */
const DIGITS: readonly FinishName[] = [
  "plastic",
  "ringBrown",
  "wireRed",
  "wireOrange",
  "wireYellow",
  "wireGreen",
  "wireBlue",
  "wirePurple",
  "wireGrey",
  "wireWhite",
];

/** The five rings of ``ohm``: three digits, a power of ten, and brown for 1 percent. */
export function rings(ohm: number): readonly FinishName[] {
  const [digits = "", power = "0"] = ohm.toExponential(2).split("e");
  const tens = Number(power) - 2;
  const digit = (n: number): FinishName => DIGITS[n] ?? "plastic";
  return [
    ...digits
      .replace(".", "")
      .split("")
      .map((one) => digit(Number(one))),
    tens === -2 ? "tin" : tens === -1 ? "gilt" : digit(tens),
    "ringBrown",
  ];
}

type Sizes = Readonly<Record<string, number>>;
const PITCH = 2.54;

/** ``n`` places a pitch apart about the middle. */
const row = (n: number): readonly number[] =>
  Array.from({ length: n }, (_, i) => (i - (n - 1) / 2) * PITCH);
/** A size the guide gives. There is no size to fall back on: it would be another part's. */
function pick(sizes: Sizes, name: string): number {
  const found = sizes[name];
  if (found === undefined) throw new Error(`a picture is drawn without its ${name}`);
  return found;
}

/** A chip with legs on two sides (along x) or on all four, its first pin dotted. */
function chip(
  kit: Kit,
  [w, l, h]: Vec3,
  [x, y, z]: Vec3,
  legs: number,
  sides: "two" | "four" = "two",
): void {
  kit.box("chip", [w, l, h], [x, y, z + 0.1 + h / 2]);
  kit.bar("ash", 0.28, 0.02, [x - w / 2 + 0.7, y + l / 2 - 0.7, z + 0.11 + h], "z", 12);
  const step = (l - 0.8) / Math.max(1, legs - 1);
  for (let i = 0; i < legs; i++) {
    const along = -l / 2 + 0.4 + i * step;
    for (const side of [-1, 1]) {
      kit.box("tin", [1, 0.28, 0.16], [x + side * (w / 2 + 0.4), y + along, z + 0.1]);
      if (sides === "four")
        kit.box("tin", [0.28, 1, 0.16], [x + along, y + side * (l / 2 + 0.4), z + 0.1]);
    }
  }
}

/** A small capacitor or resistor soldered flat: a body between two tinned ends. */
function flat(kit: Kit, finish: FinishName, [w, l, h]: Vec3, [x, y, z]: Vec3): void {
  kit.box(finish, [w, l * 0.6, h], [x, y, z + h / 2]);
  for (const side of [-1, 1])
    kit.box("tin", [w * 1.02, l * 0.22, h * 1.02], [x, y + side * l * 0.39, z + h / 2]);
}

/** The pins under a board: a black strip and a square pin through each place. */
function pins(kit: Kit, at: number, ys: readonly number[], down = 8.4): void {
  const length = ys.length * PITCH;
  kit.box("plastic", [2.5, length, 2.5], [at, 0, -1.25]);
  for (const y of ys) {
    kit.box("gilt", [0.64, 0.64, down + 1.9], [at, y, (1.9 - down) / 2]);
    kit.bar("tin", 0.75, 0.5, [at, y, 1.75], "z", 12);
  }
}

function gearmotor(kit: Kit): void {
  // The D-shaped shaft, its flat towards y, and the brass bushing round it.
  const shaft = new Shape();
  const edge = Math.acos(1.5 / 2);
  shaft.absarc(0, 0, 2, Math.PI / 2 + edge, Math.PI / 2 - edge + 2 * Math.PI, false);
  kit.plate("steel", shaft, 12.5);
  kit.turned("brass", [[2.05, 0], [3.5, 0], [3.5, 2.2], [3.2, 2.5], [2.05, 2.5]]); // prettier-ignore
  // The gearbox: a face plate, the gear housing in rings, all 25 mm across.
  kit.plate("aluminium", disc(12.5), 2.4, [0, 0, -2.4], {
    holes: [
      { x: 8.5, y: 0, r: 1.5 },
      { x: -8.5, y: 0, r: 1.5 },
    ],
  });
  kit.bar("hole", 12.2, 0.3, [0, 0, -2.5]);
  for (const [top, tall] of [
    [-2.65, 8.8],
    [-11.65, 9.35],
  ] as const) {
    kit.bar("aluminium", 12.5, tall, [0, 0, top - tall / 2], "z", 48);
    kit.bar("darkSteel", 12.3, 0.3, [0, 0, top + 0.1], "z", 48);
  }
  for (const y of [8.5, -8.5]) {
    kit.turned("steel", [[0, 0.7], [1.6, 0.6], [2.4, 0]], [0, y, 0], "z", 20); // prettier-ignore
    kit.box("darkSteel", [2.6, 0.5, 0.1], [0, y, 0.68]);
    kit.box("darkSteel", [0.5, 2.6, 0.1], [0, y, 0.68]);
  }
  // The motor's steel can, with the two slots every such can has.
  kit.bar("steel", 12.2, 30.8, [0, 0, -36.4], "z", 48);
  for (const y of [11.75, -11.75]) kit.box("hole", [5.5, 1.2, 1.8], [0, y, -48.4]);
  // The encoder: its board, its cap, and the six coloured wires out of the side.
  kit.bar("boardGreen", 11.6, 1.1, [0, 0, -53], "z", 40);
  kit.turned(
    "plastic",
    [[0, -66.5], [11.6, -66.5], [12.5, -65.7], [12.5, -54.4], [11.4, -54.4], [11.4, -52.2], [12.5, -52.2], [12.5, -51.8]], // prettier-ignore
    [0, 0, 0],
    "z",
    48,
  );
  kit.box("nylonPale", [3.4, 15, 4.4], [11.6, 0, -56]);
  const colours = ["wireRed", "wireBlack", "wireGreen", "wireBlue", "wireYellow", "wireWhite"];
  colours.forEach((colour, i) => {
    const y = (2.5 - i) * 2.05;
    kit.bar(colour as FinishName, 0.7, 5.2, [15.8, y, -56], "x", 12);
  });
}

function disc(radius: number): Shape {
  const s = new Shape();
  s.absarc(0, 0, radius, 0, 2 * Math.PI, false);
  return s;
}

function arduinoMicro(kit: Kit): void {
  const ys = row(17);
  const holes: Hole[] = [7.62, -7.62].flatMap((x) => ys.map((y) => ({ x, y, r: 0.5 })));
  kit.plate("boardTeal", rounded(17.8, 48.2, 0.8), 1.6, [0, 0, 0], { holes });
  kit.pads("gilt", holes, 1.6);
  pins(kit, 7.62, ys);
  pins(kit, -7.62, ys);
  // The micro USB socket, over the edge.
  kit.plate("tin", rounded(7.6, 2.7, 0.7), 5.6, [0, 25.2, 3], { turn: [Math.PI / 2, 0, 0] });
  kit.box("hole", [6.4, 0.2, 1.7], [0, 25.25, 3]);
  // The processor, its crystal, the regulator, the reset button and the small parts.
  kit.plate("chip", rounded(7, 7, 0.2), 0.9, [0, 1.5, 1.7], { turn: [0, 0, Math.PI / 4] });
  kit.plate("tin", rounded(7.5, 7.5, 0.2), 0.12, [0, 1.5, 1.62], { turn: [0, 0, Math.PI / 4] });
  kit.plate("tin", rounded(3.2, 2.5, 0.3), 0.8, [-2.5, 9.4, 1.6]);
  chip(kit, [3.4, 6.4, 1.5], [2.6, 14.2, 1.6], 3);
  kit.box("tin", [3.9, 3, 1], [0, -10.6, 2.1]);
  kit.bar("plastic", 0.95, 0.7, [0, -10.6, 2.9], "z", 20);
  for (const [x, y] of [
    [-3.6, 14],
    [-3.6, 17.4],
    [4.6, 8.6],
    [-4.4, -4.6],
    [4.4, -4.6],
    [2.4, -6.6],
  ] as const)
    // prettier-ignore
    flat(kit, "ceramic", [0.9, 1.8, 0.7], [x, y, 1.6]);
  flat(kit, "lamp", [0.8, 1.6, 0.5], [4.4, 20.4, 1.6]);
  flat(kit, "wireYellow", [0.8, 1.6, 0.5], [-4.4, 20.4, 1.6]);
  // The six programming pins at the far end.
  kit.box("plastic", [7.6, 5, 2.4], [0, -19.8, 2.8]);
  for (const x of [-2.54, 0, 2.54])
    for (const y of [-21.07, -18.53]) kit.box("gilt", [0.64, 0.64, 8.4], [x, y, 5.8]);
  kit.print("ARDUINO MICRO", 11.5, 1.9, [0, -14.6, 1.63]);
}

function mpu6050(kit: Kit): void {
  const ys = row(8);
  const pads = ys.map((y) => ({ x: -7.62, y, r: 0.5 }));
  const mounts = [6.35, -5.1].flatMap((x) =>
    [11, -11].map((y) => ({ x, y: x < 0 ? y * 1.02 : y * 0.92, r: 1.2 })),
  );
  const holes = [...pads, ...mounts.filter((m) => m.x > 0)];
  kit.plate("boardBlack", rounded(17.8, 25.4, 2), 1.6, [0, 0, 0], { holes });
  kit.pads("gilt", holes, 1.6);
  // A socket at each end, the sensor in the middle, a regulator and small parts.
  for (const side of [-1, 1]) {
    kit.box("plastic", [6, 4.2, 2.9], [1.2, side * 10.4, 3.05]);
    kit.box("hole", [4.6, 0.2, 1.4], [1.2, side * 12.55, 3.1]);
    for (const x of [-0.3, 0.7, 1.7, 2.7]) kit.box("tin", [0.3, 1, 0.15], [x, side * 7.9, 1.7]);
  }
  kit.plate("chip", rounded(4, 4, 0.15), 0.9, [1.2, 0, 1.6]);
  kit.bar("ash", 0.25, 0.03, [-0.2, 1.4, 2.52], "z", 12);
  chip(kit, [1.7, 2.9, 1], [6.2, -4, 1.6], 3);
  for (const [x, y] of [
    [-2.6, 3.6],
    [-2.6, -3.6],
    [5.6, 3.4],
    [5.6, 0.6],
    [-3.4, 0],
  ] as const)
    // prettier-ignore
    flat(kit, "ceramic", [0.8, 1.5, 0.6], [x, y, 1.6]);
  // The printed arrow of its X axis, which points to the robot's front.
  kit.box("silk", [4.2, 0.35, 0.03], [4.4, 5.6, 1.63]);
  kit.plate("silk", outline([[0, -0.9], [1.7, 0], [0, 0.9]]), 0.03, [6.3, 5.6, 1.62]); // prettier-ignore
  kit.print("X", 1.6, 1.6, [2, 6.7, 1.64], [0, 0, -Math.PI / 2]);
  kit.print("MPU-6050", 7, 1.3, [-5.6, 0, 1.64], [0, 0, -Math.PI / 2]);
}

function sharp(kit: Kit): void {
  const back: Vec3 = [Math.PI / 2, Math.PI / 2, 0];
  // The two ears with their holes, and the ribs that carry them.
  for (const side of [-1, 1]) {
    const ear = new Shape();
    ear.moveTo(side * 14, -3.75);
    ear.lineTo(side * 18.5, -3.75);
    ear.absarc(side * 18.5, 0, 3.75, -Math.PI / 2, Math.PI / 2, side < 0);
    ear.lineTo(side * 14, 3.75);
    kit.plate("plastic", ear, 1.5, [0, 0, 0], {
      holes: [{ x: side * 18.5, y: 0, r: 1.6 }],
      turn: back,
    });
    kit.plate(
      "plastic",
      outline([
        [1.5, 14.7],
        [5.2, 14.7],
        [1.5, 16.2],
      ]),
      1.2,
      [0, 0, -3.75],
      {
        // prettier-ignore
        turn: side < 0 ? [Math.PI, 0, 0] : [0, 0, 0],
      },
    );
  }
  kit.box("plastic", [7.2, 29.5, 13], [3.6, 0, 0]);
  kit.box("plastic", [4.3, 29.5, 8.4], [9.35, 0, 0]);
  // The two windows: the small one sends light, the wide one sees it come back.
  for (const [y, wide, eye] of [
    [-10.25, 7.5, -10.25],
    [5.8, 16.3, 9.75],
  ] as const) {
    kit.box("plastic", [2, wide, 7.2], [12.5, y, 0]);
    kit.box("lens", [0.3, wide - 1.2, 6], [13.4, y, 0]);
    kit.turned("lens", [[2.9, 0], [2.7, 0.7], [1.9, 1.3], [0, 1.6]], [12.6, eye, 0], "x", 28); // prettier-ignore
  }
  // The board's end and the white socket for the cable, on the side away from the stamp.
  kit.box("ceramic", [1.2, 10.1, 6.4], [3.9, 0, -9.2]);
  kit.box("nylonPale", [4.9, 10.1, 4.6], [6.95, 0, -10.1]);
  kit.box("hole", [3.4, 8.2, 0.2], [7.1, 0, -12.36]);
  for (const y of [-2, 0, 2]) kit.box("tin", [0.5, 0.5, 2.4], [7.1, y, -11.4]);
  kit.print("SHARP\n2Y0A21 F", 11, 3.4, [3.4, 0, 6.53], [0, 0, Math.PI / 2], "ash");
}

/** A board of Pololu's size with its pads. */
function carrier(kit: Kit, length: number, places: readonly number[], across: number): void {
  const holes = [across, -across].flatMap((x) => places.map((y) => ({ x, y, r: 0.5 })));
  kit.plate("boardGreen", rounded(15.24, length, 0.4), 1.02, [0, 0, 0], { holes });
  kit.pads("tin", holes, 1.02, 0.4);
}

function driver(kit: Kit): void {
  const ys = row(8);
  carrier(kit, 20.32, ys, 6.35);
  chip(kit, [5.6, 8, 1.2], [0, -1.4, 1.02], 12);
  kit.print("TB6612", 4.6, 1.3, [0, -1.4, 2.34], [0, 0, Math.PI / 2], "ash");
  flat(kit, "ceramic", [1.6, 3.2, 1.4], [-1.8, 6.4, 1.02]);
  flat(kit, "ceramic", [1.6, 3.2, 1.4], [1.6, 6.4, 1.02]);
  flat(kit, "ceramic", [0.8, 1.6, 0.6], [0, -7.8, 1.02]);
}

function slideSwitch(kit: Kit): void {
  carrier(kit, 15.24, [5.08, 2.54, 6.6], 6.35);
  // The switch's steel can with its lever over the edge, and the two transistors.
  kit.box("tin", [8.6, 3.5, 1.4], [0, -5.3, 1.74]);
  kit.box("hole", [5.4, 0.2, 0.9], [0, -7.08, 1.75]);
  kit.box("plastic", [2, 2.2, 0.8], [1.2, -7.6, 1.75]);
  chip(kit, [4, 4.9, 1.1], [-1.6, 1.6, 1.02], 4);
  chip(kit, [1.4, 2.9, 1], [4, -0.6, 1.02], 3);
  flat(kit, "plastic", [0.8, 1.6, 0.5], [4, 3.6, 1.02]);
  flat(kit, "ceramic", [0.8, 1.6, 0.6], [2.6, 5.8, 1.02]);
  kit.print("OFF  ON", 7, 1.1, [0, -2.6, 1.05]);
}

function breadboard(kit: Kit): void {
  const rows = row(30);
  const columns = [3.81, 6.35, 8.89, 11.43, 13.97];
  const rails = [19.05, 21.59];
  const holes: Hole[] = [];
  for (const y of rows)
    for (const x of [...columns, ...rails])
      for (const side of [-1, 1]) holes.push({ x: side * x, y, r: 0.5 });
  kit.plate("boardBrown", rounded(50.8, 81.28, 2), 1.6);
  for (const { x, y } of holes) {
    kit.add("copper", new RingGeometry(0.45, 0.95, 10), [x, y, 1.63]);
    kit.add("hole", new RingGeometry(0, 0.46, 8), [x, y, 1.625]);
  }
  // The copper that joins five holes of a row, and the four long lines with their colours.
  for (const y of rows)
    for (const side of [-1, 1]) kit.box("copper", [10.2, 0.45, 0.02], [side * 8.89, y, 1.61]);
  for (const side of [-1, 1]) {
    kit.box("wireRed", [0.5, 74, 0.03], [side * 23.4, 0, 1.62]);
    kit.box("wireBlue", [0.5, 74, 0.03], [side * 17.2, 0, 1.62]);
    for (const x of rails) kit.box("copper", [0.45, 74, 0.02], [side * x, 0, 1.61]);
  }
}

function socketStrip(kit: Kit, sizes: Sizes): void {
  const [length, height] = [pick(sizes, "length"), pick(sizes, "height")];
  const places = row(Math.max(1, Math.round(length / PITCH)));
  kit.box("plastic", [2.5, length, height], [0, 0, height / 2]);
  for (const y of places) {
    kit.box("hole", [0.9, 0.9, 0.04], [0, y, height + 0.01]);
    kit.box("gilt", [0.6, 0.3, 2.4], [0, y, -1.1]);
  }
}

function lipo(kit: Kit, sizes: Sizes): void {
  const [w, l, h] = [pick(sizes, "width"), pick(sizes, "length"), pick(sizes, "height")];
  // Two flat cells in one blue sleeve, its ends black.
  kit.plate("shrink", rounded(w, h, 3.2), l - 6, [0, l / 2 - 3, 0], {
    turn: [Math.PI / 2, 0, 0],
    bevel: 0.6,
  });
  kit.plate("plastic", rounded(w - 1.6, h - 1.6, 2.6), l, [0, l / 2, 0], {
    turn: [Math.PI / 2, 0, 0],
    bevel: 0.8,
  });
  kit.box("silk", [w - 9, l * 0.52, 0.06], [0, 0, h / 2 + 0.01]);
  kit.print("LiPo 2S\n7.4 V", l * 0.46, w * 0.46, [0, 0, h / 2 + 0.08], [0, 0, Math.PI / 2], "shrink"); // prettier-ignore
  for (const side of [-1, 1])
    kit.print("LiPo 2S  7.4 V", l * 0.6, h * 0.36, [(side * w) / 2 + side * 0.06, 0, 0], [Math.PI / 2, (side * Math.PI) / 2, 0]); // prettier-ignore
  // The two thick wires to the yellow plug, and the thin ones of the balance plug.
  const end = l / 2;
  // The plug lies folded back over the cells.
  const plug: Vec3 = [0, end - 12, h / 2 + 16];
  // The plus wire goes to the flat side of the plug and the minus wire to the side with the cut
  // corners: the + moulded into the plastic is on the flat side.
  for (const [side, colour] of [
    [-1, "wireRed"],
    [1, "wireBlack"],
  ] as const)
    kit.wire(
      colour,
      [
        [side * 5, end - 1, h / 6],
        [side * 5, end + 5, h / 2 - 4],
        [side * 4.4, end + 8, h / 2 + 5],
        [side * 3.8, end + 4, plug[2] - 1],
        [side * 3.6, plug[1] + 7, plug[2]],
      ],
      1.5,
    );
  kit.box("nylonPale", [8.4, 6, 5], [-9, end + 4, 1]);
  (["wireBlack", "wireWhite", "wireRed"] as const).forEach((colour, i) => {
    kit.wire(colour, [[-11.5 + i * 2.5, end - 1, -1], [-11.5 + i * 2.5, end + 2.5, 1]], 0.6); // prettier-ignore
  });
  xt60(kit, plug, -1, "holes");
}

/**
 * The face of an XT60, smaller all round by ``inside``: its flat side, which is plus, at negative
 * x, and its two cut corners, on the side that is minus, at positive x.
 */
function xt60Face(inside = 0): Shape {
  const [x, y, cut] = [8 - inside, 4 - inside, 2.5 - inside * 0.6];
  return outline([[-x, -y], [x - cut, -y], [x, -y + cut], [x, y - cut], [x - cut, y], [-x, y]]); // prettier-ignore
}

/**
 * Half of an XT60 pair about ``at``, its mouth towards ``way`` along y. A battery has the half
 * with two holes, so nothing can touch its live metal. What takes the power should have the two
 * pins, and is drawn with what its part number says it has.
 */
function xt60(kit: Kit, [x, y, z]: Vec3, way: 1 | -1, half: "pins" | "holes"): void {
  const turn: Vec3 = [Math.PI / 2, 0, 0];
  const pinned = half === "pins";
  // Behind the pins the block is full; round them it is a hollow rim, 9 mm deep.
  const [mouth, floor] = [y + way * 8, y + way * (pinned ? -1 : 8)];
  const back = y - way * 8;
  kit.plate("xt60", xt60Face(), Math.abs(floor - back), [x, Math.max(floor, back), z], { turn });
  if (pinned) {
    const rim = xt60Face();
    rim.holes.push(xt60Face(1));
    kit.plate("xt60", rim, 9, [x, Math.max(floor, mouth), z], { turn });
    // The hollow is dark, as it is in the hand, so that the bright pins are what is seen in it.
    const lining = xt60Face(0.99);
    lining.holes.push(xt60Face(1.1));
    kit.plate("hole", lining, 8.4, [x, Math.max(floor, floor + way * 8.4), z], { turn });
    kit.plate("hole", xt60Face(1), 0.1, [x, Math.max(floor, floor + way * 0.1), z], { turn });
  }
  for (const at of [-3.6, 3.6]) {
    if (pinned) {
      kit.bar("pin", 1.75, 7.8, [x + at, floor + way * 3.9, z], "y", 24);
      kit.turned("pin", [[1.75, 0], [1.3, way * 0.6], [0, way * 0.6]], [x + at, floor + way * 7.8, z], "y", 24); // prettier-ignore
      kit.bar("gilt", 2, 3, [x + at, back - way * 1.5, z], "y", 20);
    } else {
      kit.bar("hole", 2.4, 0.3, [x + at, mouth, z], "y", 20);
      kit.bar("gilt", 2, 0.4, [x + at, back, z], "y", 20);
    }
  }
  // The grip's lines, on the full part of the block.
  for (const line of pinned ? [-6.5, -4.5, -2.5] : [-3, 0, 3])
    kit.box("xt60", [14, 0.7, 8.5], [x - 0.6, y + way * line, z]);
}

function fuseHolder(kit: Kit, sizes: Sizes): void {
  const [l, r] = [pick(sizes, "length"), pick(sizes, "radius")];
  const half = l / 2;
  kit.turned(
    "plastic",
    [[0, -half], [1.8, -half], [2.4, -half + 5], [r * 0.86, -half + 7], [r * 0.86, 1]], // prettier-ignore
    [0, 0, 0],
    "y",
  );
  kit.turned(
    "plastic",
    [[r * 0.8, 0], [r, 0.4], [r, half - 8], [r * 0.8, half - 6.4], [2.4, half - 5], [1.8, half], [0, half]], // prettier-ignore
    [0, 0, 0],
    "y",
  );
  for (let i = 0; i < 14; i++) {
    const turn = (i / 14) * 2 * Math.PI;
    kit.box(
      "plastic",
      [0.6, half - 9.5, 0.6],
      [r * Math.sin(turn), half / 2 - 3.4, r * Math.cos(turn)],
      [0, turn, 0],
    );
  }
  kit.bar("silk", r * 0.875, 1.6, [0, -3, 0], "y");
  kit.bar("wireRed", 1, 2.4, [0, half, 0], "y", 14);
  kit.bar("wireRed", 1, 2.4, [0, -half, 0], "y", 14);
}

function resistor(kit: Kit, ohm: number): void {
  kit.turned(
    "resistorBlue",
    [[0, -3.15], [0.7, -3.1], [1.2, -2.7], [1.2, -1.9], [0.95, -1.5], [0.95, 1.5], [1.2, 1.9], [1.2, 2.7], [0.7, 3.1], [0, 3.15]], // prettier-ignore
    [0, 0, 1.2],
    "x",
    20,
  );
  rings(ohm).forEach((colour, i) => {
    const x = [-2.3, -1, 0, 1, 2.3][i] ?? 0;
    kit.bar(colour, Math.abs(x) > 2 ? 1.22 : 0.98, 0.45, [x, 0, 1.2], "x", 20);
  });
  for (const side of [-1, 1])
    kit.wire("tin", [[side * 3, 0, 1.2], [side * 4.6, 0, 1.2], [side * 5.08, 0, 0.7], [side * 5.08, 0, -1.4]], 0.28); // prettier-ignore
}

function capacitor(kit: Kit, sizes: Sizes): void {
  const [r, l] = [pick(sizes, "radius"), pick(sizes, "length")];
  kit.turned(
    "shrink",
    [[r - 0.6, 0], [r, 0.3], [r, 1.2], [r - 0.25, 1.6], [r, 2], [r, l - 0.3], [r - 0.5, l]], // prettier-ignore
    [0, 0, 0],
    "z",
    36,
  );
  kit.bar("aluminium", r - 0.45, 0.1, [0, 0, l - 0.03], "z", 32);
  kit.box("darkSteel", [r * 1.3, 0.25, 0.03], [0, 0, l + 0.03]);
  kit.box("darkSteel", [0.25, r * 1.3, 0.03], [0, 0, l + 0.03]);
  kit.bar("plastic", r - 0.6, 0.2, [0, 0, 0.1], "z", 32);
  // The pale stripe down the minus side.
  for (const turn of [-0.24, -0.08, 0.08, 0.24])
    kit.box(
      "silk",
      [0.12, 0.72, l - 3],
      [r * Math.cos(turn), r * Math.sin(turn), l / 2 + 0.6],
      [0, 0, turn],
    );
  for (const x of [-1.75, 1.75]) kit.bar("tin", 0.3, 3.4, [x, 0, -1.7], "z", 10);
}

function foamPad(kit: Kit, sizes: Sizes): void {
  const [w, d] = [pick(sizes, "width"), pick(sizes, "depth")];
  const [out, inn] = [pick(sizes, "tall_outside"), pick(sizes, "tall_inside")];
  const side = outline([[-w / 2, -inn], [w / 2, -out], [w / 2, 0], [-w / 2, 0]]); // prettier-ignore
  kit.plate("foam", side, d, [0, d / 2, 0], { turn: [Math.PI / 2, 0, 0], bevel: 0.3 });
}

/** A hexagon ``across`` its flats, its hole ``bore`` wide. */
function hexagon(across: number): Shape {
  const r = across / Math.sqrt(3);
  return outline(
    Array.from({ length: 6 }, (_, i) => [
      r * Math.cos((i * Math.PI) / 3),
      r * Math.sin((i * Math.PI) / 3),
    ]),
  );
}

function nut(kit: Kit, sizes: Sizes, lock: boolean): void {
  const [af, h] = [pick(sizes, "across_flats"), pick(sizes, "height")];
  const steel = lock ? h - 1.2 : h;
  kit.plate("steel", hexagon(af), steel, [0, 0, -h / 2], {
    holes: [{ x: 0, y: 0, r: 1.5 }],
    bevel: 0.18,
  });
  if (!lock) return;
  // The plastic ring in the raised collar is what makes it a lock nut.
  const top = steel - h / 2;
  kit.turned("steel", [[2.6, top], [2.6, h / 2 - 0.2], [2.3, h / 2], [2.05, h / 2]]); // prettier-ignore
  kit.turned("nylon", [[2.1, h / 2 - 0.1], [1.4, h / 2 - 0.1], [1.4, top]], [0, 0, 0], "z", 28); // prettier-ignore
}

/** A socket head screw of M2: 3.8 mm of head, 2 mm tall. */
function smallScrew(kit: Kit, sizes: Sizes): void {
  kit.turned("steel", threaded(1, pick(sizes, "length"), 0, 0.4), [0, 0, 0], "z", 18);
  kit.turned("darkSteel", [[0, 0], [1.9, 0], [1.9, 1.8], [1.7, 2], [0, 2]], [0, 0, 0], "z", 32); // prettier-ignore
  kit.plate("hole", hexagon(1.5), 0.04, [0, 0, 2.005]);
}

function screw(kit: Kit, sizes: Sizes, head: "socket" | "button" | "none"): void {
  const length = pick(sizes, "length");
  kit.turned("steel", threaded(1.5, length), [0, 0, 0], "z", 20);
  if (head === "none") {
    kit.plate("hole", hexagon(1.5), 0.04, [0, 0, 0.01]);
    return;
  }
  const [r, h] = head === "socket" ? [2.75, 3] : [2.85, 1.65];
  if (head === "socket") {
    kit.turned("darkSteel", [[0, 0], [r, 0], [r, h - 0.3], [r - 0.3, h], [0, h]], [0, 0, 0], "z", 36); // prettier-ignore
    for (let i = 0; i < 24; i++) {
      const turn = (i / 24) * 2 * Math.PI;
      kit.box(
        "darkSteel",
        [0.22, 0.3, h - 0.8],
        [r * Math.cos(turn), r * Math.sin(turn), h / 2 - 0.1],
        [0, 0, turn],
      );
    }
  } else
    kit.turned("darkSteel", [[0, 0], [r, 0], [r, 0.4], [r * 0.86, 1], [r * 0.55, h], [0, h]], [0, 0, 0], "z", 36); // prettier-ignore
  kit.plate("hole", hexagon(head === "socket" ? 2.5 : 2), 0.04, [0, 0, h + 0.005]);
}

function washer(kit: Kit, sizes: Sizes): void {
  const [out, inn, h] = [pick(sizes, "outer"), pick(sizes, "inner"), pick(sizes, "height")];
  kit.turned("steel", [[inn / 2, -h / 2], [out / 2, -h / 2], [out / 2, h / 2], [inn / 2, h / 2], [inn / 2, -h / 2]], [0, 0, 0], "z", 32); // prettier-ignore
}

function strap(kit: Kit, sizes: Sizes): void {
  const [w, span] = [pick(sizes, "width"), pick(sizes, "span")];
  const [t, drop] = [pick(sizes, "thick"), pick(sizes, "drop")];
  kit.box("plastic", [span, w, t], [0, 0, t / 2]);
  for (const side of [-1, 1])
    kit.box("plastic", [1, w, drop], [side * (span / 2 - 0.5), 0, t - drop / 2]);
  for (const y of [-w / 2 + 1.2, w / 2 - 1.2]) kit.box("ash", [span, 0.35, 0.05], [0, y, t + 0.02]);
}

/** One round cell, its raised pole up. */
function cell(kit: Kit, sizes: Sizes): void {
  const [r, l] = [pick(sizes, "radius"), pick(sizes, "length")];
  kit.bar("steel", r - 0.3, 0.4, [0, 0, 0.2]);
  kit.turned("shrink", [[0, 0.2], [r, 0.5], [r, l * 0.66]], [0, 0, 0], "z", 40); // prettier-ignore
  kit.turned("brass", [[r, l * 0.66], [r, l - 1.8], [r - 0.7, l - 1.2], [0, l - 1.2]], [0, 0, 0], "z", 40); // prettier-ignore
  kit.bar("tin", r * 0.37, 1.6, [0, 0, l - 0.8]);
}

/** A glass or ceramic tube between two metal caps, lying along y. */
function cartridge(kit: Kit, sizes: Sizes, tube: FinishName): void {
  const [r, l] = [pick(sizes, "radius"), pick(sizes, "length")];
  const cap = l * 0.19;
  kit.bar(tube, r * 0.93, l - 2 * cap, [0, 0, 0], "y", 28);
  if (tube === "glass") kit.bar("tin", 0.12, l - 2 * cap, [0, 0, 0], "y", 8);
  for (const side of [-1, 1]) kit.bar("tin", r, cap, [0, side * (l / 2 - cap / 2), 0], "y", 32);
}

/** A spring clip that holds one end of a fuse, open upwards, on two pins. */
function fuseClip(kit: Kit, sizes: Sizes): void {
  const [w, l, h] = [pick(sizes, "width"), pick(sizes, "length"), pick(sizes, "height")];
  const t = 0.4;
  kit.box("tin", [w * 0.7, l, t], [0, 0, t / 2]);
  for (const side of [-1, 1]) {
    const arm = outline([
      [side * w * 0.35, 0],
      [side * (w / 2), h * 0.4],
      [side * w * 0.36, h * 0.82],
      [side * (w / 2), h],
      [side * (w / 2 - t), h],
      [side * (w * 0.36 - t), h * 0.82],
      [side * (w / 2 - t), h * 0.4],
      [side * (w * 0.35 - t), 0],
    ]);
    kit.plate("tin", arm, l, [0, l / 2, 0], { turn: [Math.PI / 2, 0, 0] });
  }
}

/** The standard camera module: its lens towards z, its ribbon socket on the back at the top. */
function camera(kit: Kit): void {
  const holes = [-10.5, 10.5].flatMap((x) => [-9.93, 2.57].map((y) => ({ x, y, r: 1.1 })));
  kit.plate("boardGreen", rounded(25, 23.86, 2), 1.12, [0, 0, 0], { holes });
  kit.pads("gilt", holes, 1.12, 1.2);
  // The sensor's own small board with its lens, and the flexible strip it hangs on.
  kit.box("plastic", [10.8, 10.8, 3.1], [0, 2.57, 2.67]);
  kit.turned("plastic", [[4.6, 4.2], [4.3, 5.6], [2.9, 8.1], [1.7, 8.1], [1.7, 7]], [0, 2.57, 0]); // prettier-ignore
  kit.bar("lens", 1.75, 0.2, [0, 2.57, 7.1]);
  kit.box("ash", [8.9, 7.3, 0.3], [0, -6.3, 1.3]);
  kit.box("plastic", [8.4, 2.6, 0.9], [0, -8.4, 1.7]);
  // The ribbon's socket.
  kit.box("ceramic", [20.8, 4.3, 3.2], [0, 9.6, -1.6]);
  kit.box("plastic", [20.8, 1.41, 3.2], [0, 11.2, -1.6]);
}

/** The control board of Pololu's balancing robot, its longer half up. */
function balboa(kit: Kit): void {
  const board = outline([
    [-34.5, -54.6], [34.5, -54.6], [34.5, -36], [15.5, -36], [15.5, -12.5], [34.5, -10],
    [34.5, 54.6], [-31, 54.6], [-34.5, 50], [-34.5, 0], [-32, -12.5], [-14, -12.5],
    [-14, -36], [-32, -36],
  ]); // prettier-ignore
  const ys = Array.from({ length: 21 }, (_, i) => 48 - i * PITCH);
  const holes = [
    ...ys.flatMap((y) => [-33, 24, 26.54, 32.5].map((x) => ({ x, y, r: 0.5 }))),
    { x: -24, y: 51, r: 1.4 },
    { x: 24, y: 51, r: 1.4 },
    { x: -5, y: -34, r: 1.4 },
    { x: 5, y: -34, r: 1.4 },
  ];
  kit.plate("boardBlack", board, 1.57, [0, 0, 0], { holes });
  kit.pads("tin", holes, 1.57, 0.35);
  kit.plate("chip", rounded(7.2, 7.2, 0.2), 0.9, [3, 22, 1.67]);
  kit.plate("tin", rounded(7.8, 7.8, 0.2), 0.12, [3, 22, 1.6]);
  for (const [x, y] of [
    [-8, 41],
    [-13, 25],
    [-25, -8],
    [25, -39],
  ] as const) {
    kit.bar("aluminium", 3.15, 6.1, [x, y, 1.57 + 3.05], "z", 28);
    kit.box("plastic", [6.6, 6.6, 0.9], [x, y, 2]);
    kit.box("plastic", [1.6, 5, 0.06], [x - 2, y, 7.7]);
  }
  chip(kit, [4, 5, 1.4], [17, 30, 1.57], 4);
  for (const x of [-8, 8]) for (const y of [-21, -29]) chip(kit, [3, 3, 0.8], [x, y, 1.57], 4);
  // The six-pin and the screen's sockets, the USB socket and the buttons with the switch.
  kit.box("plastic", [18, 5, 2.5], [0, 35.5, 2.8]);
  for (let i = 0; i < 7; i++)
    for (const y of [34.2, 36.8]) kit.box("gilt", [0.64, 0.64, 5.4], [-7.6 + i * PITCH, y, 4.4]);
  kit.plate("tin", rounded(7.6, 5.4, 0.5), 2.7, [-32, 47, 1.57], { turn: [0, 0, 1.35] });
  for (const x of [-24, -6, 8, 20]) {
    kit.box("tin", [3.6, 3.6, 1.2], [x, -48, 2.2]);
    kit.bar("plastic", 0.9, 0.7, [x, -48, 3.1], "z", 18);
  }
  for (const [x, y] of [
    [-22, 38],
    [-20, 14],
    [12, 8],
    [20, 2],
    [-14, 4],
    [-4, 8],
    [14, 44],
  ] as const)
    flat(kit, "ceramic", [1.2, 2.2, 0.8], [x, y, 1.57]);
  kit.print("Balboa 32U4", 22, 3.6, [-4, 1, 1.62]);
}

/**
 * That robot without its wheels, as its maker sells it to be built: x along its axle, y up when it
 * balances, z out of its board. Its rails with their holes, its battery tray, both gearboxes.
 */
function balboaKit(kit: Kit): void {
  const board = new Kit();
  balboa(board);
  for (const { geometry, finish, print } of board.done())
    if (print === null) kit.add(finish, geometry, [0, 3.8, 0]);
  kit.box("darkPlastic", [62, 95.5, 18.8], [0, -0.25, -9.5]);
  kit.box("plastic", [59.6, 101, 2.2], [0, 4.7, -19.9]);
  for (const y of [-34, -17, 0, 17, 34]) kit.box("darkPlastic", [44, 1.4, 0.8], [0, y, -21.2]);
  const holes = [5, 12.5, 20, 27.5, 35, 42.5].map((y) => ({ x: 0, y: y - 23.85, r: 1.6 }));
  for (const side of [1, -1]) {
    kit.plate("plastic", rounded(10, 47.3, 1), 10, [side * 36 - 5, 23.85, -9.7], {
      holes,
      turn: [0, Math.PI / 2, 0],
    });
    kit.box("plastic", [10, 6.8, 14], [side * 36, -44.4, -10]);
    kit.box("darkPlastic", [12.2, 27.9, 37.4], [side * 37.1, -19.85, -4.3]);
    kit.bar("plastic", 6, 0.8, [side * 43, -19.86, -9.68], "x");
    kit.bar("steel", 1.5, 10.5, [side * 48.25, -19.86, -9.68], "x");
    kit.bar("steel", 5, 14, [side * 24, -19.86, 7], "x");
  }
}

/** The small gearmotor: its shaft towards z, its front plate's face at 0. */
function microGearmotor(kit: Kit): void {
  const flat3 = Math.acos(1 / 1.5);
  const shaft = new Shape();
  shaft.absarc(0, 0, 1.5, Math.PI / 2 + flat3, Math.PI / 2 - flat3 + 2 * Math.PI, false);
  kit.plate("steel", shaft, 10);
  kit.turned("brass", [[1.55, 0], [2, 0], [2, 0.7], [1.55, 0.7]]); // prettier-ignore
  const mounts = [-4.5, 4.5].map((x) => ({ x, y: 0, r: 0.8 }));
  kit.plate("brass", rounded(12, 10, 0.8), 0.9, [0, 0, -0.9], { holes: mounts });
  for (const z of [-5.6, -9]) kit.plate("brass", rounded(12, 10, 0.8), 0.7, [0, 0, z]);
  for (const [x, y] of [
    [3.8, 2.9],
    [-3.8, -2.9],
  ] as const) {
    kit.bar("brass", 0.95, 8, [x, y, -4.6], "z", 16);
    kit.bar("steel", 1.3, 0.3, [x, y, 0.1], "z", 20);
  }
  kit.turned("steel", geared(3.1, 14), [-1.6, 1, -3.4], "z", 28);
  kit.turned("steel", geared(2.6, 14), [2, -1.2, -7], "z", 28);
  // The motor's can, flat on two sides, and its end cap with the two tabs and the rear shaft.
  const can = new Shape();
  const half = Math.asin(5 / 6);
  can.absarc(0, 0, 6, -half, half, false);
  can.absarc(0, 0, 6, Math.PI - half, Math.PI + half, false);
  kit.plate("steel", can, 13.4, [0, 0, -22.4], { curve: 14 });
  kit.plate("plastic", rounded(12, 10, 2.5), 2, [0, 0, -24.4]);
  kit.bar("tin", 2.5, 0.8, [0, 0, -24.8]);
  kit.bar("steel", 0.5, 5.8, [0, 0, -27.3], "z", 14);
  for (const x of [-3.1, 3.1]) kit.box("tin", [0.3, 2, 1.8], [x, 0, -25.3]);
}

/** A wheel's rim as a turned profile, so thin that its teeth would not be seen. */
const geared = (r: number, n: number): readonly (readonly [number, number])[] => [
  [0, 0],
  [r, 0],
  [r, n / 14],
  [0, n / 14],
];

/** A straight miter gear of 20 teeth: its hub's back at 0, its teeth narrowing towards z. */
function miterGear(kit: Kit, sizes: Sizes): void {
  const [bore, outer] = [pick(sizes, "bore") / 2, pick(sizes, "outer_radius")];
  const [hub, hubLong] = [pick(sizes, "hub_radius"), pick(sizes, "hub_length")];
  const length = pick(sizes, "length");
  kit.turned("steel", [[bore, 0], [hub, 0], [hub, hubLong], [bore, hubLong]]); // prettier-ignore
  const tall = length - hubLong;
  // The teeth stand on a cone of 45 degrees, as every pair that turns a corner one to one has.
  const small = Math.max(outer - tall, bore + 1);
  const root = outer * 0.88;
  kit.turned("steel", [[bore, hubLong], [root, hubLong], [small * 0.88, length], [bore, length]]); // prettier-ignore
  const teeth = 20;
  for (let i = 0; i < teeth; i++) {
    const turn = (i / teeth) * 2 * Math.PI;
    const wide = (Math.PI * outer) / teeth / 2;
    const tooth = new BufferGeometry();
    const ring = (r: number, z: number, half: number): Vec3[] => [
      [r * Math.cos(turn) + half * Math.sin(turn), r * Math.sin(turn) - half * Math.cos(turn), z],
      [r * Math.cos(turn) - half * Math.sin(turn), r * Math.sin(turn) + half * Math.cos(turn), z],
    ];
    const share = small / outer;
    const [a, b] = ring(root * 0.98, hubLong, wide);
    const [c, d] = ring(outer, hubLong, wide * 0.55);
    const [e, f] = ring(small * 0.86, length, wide * share);
    const [g, h] = ring(small, length, wide * 0.55 * share);
    const at = [a, b, c, d, e, f, g, h] as Vec3[];
    const faces = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]; // prettier-ignore
    tooth.setAttribute(
      "position",
      new Float32BufferAttribute(
        faces.flatMap((n) => at[n] ?? []),
        3,
      ),
    );
    tooth.computeVertexNormals();
    kit.add("steel", tooth);
  }
  kit.bar("hole", Math.min(0.9, hubLong * 0.3), 0.1, [0, hub, hubLong / 2], "y", 16);
}

/** A six-sided spacer with a thread through it. */
function standoff(kit: Kit, sizes: Sizes): void {
  const [af, l] = [pick(sizes, "across_flats"), pick(sizes, "length")];
  const bore = pick(sizes, "bore") / 2;
  kit.plate("aluminium", hexagon(af), l, [0, 0, 0], {
    holes: [{ x: 0, y: 0, r: bore }],
    bevel: 0.15,
  });
}

/** A ring held on its shaft by a small screw from its side. */
function collar(kit: Kit, sizes: Sizes): void {
  const [out, inn, h] = [pick(sizes, "outer"), pick(sizes, "bore"), pick(sizes, "height")];
  const [r, b] = [out / 2, inn / 2];
  kit.turned("steel", [[b, -h / 2], [r - 0.2, -h / 2], [r, -h / 2 + 0.2], [r, h / 2 - 0.2], [r - 0.2, h / 2], [b, h / 2], [b, -h / 2]], [0, 0, 0], "z", 40); // prettier-ignore
  kit.bar("hole", Math.min(0.8, h * 0.25), 0.1, [0, r, 0], "y", 16);
}

/** A thin ring with spring teeth inside, pushed over a shaft's end. */
function pushRing(kit: Kit, sizes: Sizes): void {
  const [out, inn, h] = [pick(sizes, "outer"), pick(sizes, "bore"), pick(sizes, "height")];
  const [r, b] = [out / 2, inn / 2];
  const body = r - (r - b) * 0.4;
  kit.turned("steel", [[body, -h / 2], [r, -h / 2], [r, h / 2], [body, h / 2], [body, -h / 2]], [0, 0, 0], "z", 40); // prettier-ignore
  for (let i = 0; i < 6; i++) {
    const turn = (i / 6) * 2 * Math.PI;
    const long = body - b + 0.1;
    const mid = b + long / 2;
    kit.box("steel", [long, b * 0.8, h], [mid * Math.cos(turn), mid * Math.sin(turn), 0], [0, 0, turn]); // prettier-ignore
  }
}

/** A ground rod with one flat along it, the flat towards y. */
function shaft(kit: Kit, sizes: Sizes): void {
  const [r, l] = [pick(sizes, "radius"), pick(sizes, "length")];
  const deep = pick(sizes, "across_flat") - r;
  if (deep >= r) {
    kit.bar("steel", r, l, [0, 0, l / 2]);
    return;
  }
  const edge = Math.acos(deep / r);
  const s = new Shape();
  s.absarc(0, 0, r, Math.PI / 2 + edge, Math.PI / 2 - edge + 2 * Math.PI, false);
  kit.plate("steel", s, l, [0, 0, 0], { curve: 24 });
}

/** The small snap-action switch: its terminals below, its lever above, its holes along z. */
function leverSwitch(kit: Kit): void {
  const holes = [
    { x: -4.75, y: 2.5, r: 1.2 },
    { x: 4.75, y: 2.5, r: 1.2 },
  ];
  const body = outline([[-10, 0], [10, 0], [10, 9.5], [0, 9.5], [-0.8, 10.2], [-10, 10.2]]); // prettier-ignore
  kit.plate("plastic", body, 6.4, [0, 0, -3.2], { holes });
  kit.plate("tin", outline([[-6.7, 10.2], [-6.4, 11], [10, 13.2], [10, 12.9], [-6.1, 10.7], [-6.4, 10.2]]), 4, [0, 0, -2]); // prettier-ignore
  kit.bar("wireRed", 1, 3, [-2.7, 10.3, 0], "z", 16);
  for (const x of [-8.1, 0.7, 8]) kit.box("tin", [0.5, 3.9, 3.2], [x, -1.95, 0]);
}

/** The three-way side-entry header of the PH series: its mouth against y, its pins down. */
function phHeader(kit: Kit): void {
  kit.box("nylonPale", [7.9, 1.2, 4.8], [0, 2.4, 2.4]);
  kit.box("nylonPale", [7.9, 6, 0.7], [0, 0, 0.35]);
  kit.box("nylonPale", [7.9, 6, 0.7], [0, 0, 4.45]);
  for (const x of [-3.6, 3.6]) kit.box("nylonPale", [0.7, 6, 4.8], [x, 0, 2.4]);
  for (const x of [-2, 0, 2]) {
    kit.box("tin", [0.5, 5, 0.5], [x, 0, 2.4]);
    kit.box("tin", [0.5, 0.5, 5.8], [x, 3.2, -0.5]);
  }
}

const DRAW: Readonly<Record<Drawing, (kit: Kit, sizes: Sizes, ohm: number) => void>> = {
  arduino_micro: arduinoMicro,
  balboa_board: balboa,
  balboa_kit: balboaKit,
  camera_module_3: camera,
  capacitor,
  cartridge_fuse: (kit, sizes) => {
    cartridge(kit, sizes, "ceramic");
  },
  foam_pad: foamPad,
  foam_tape: (kit, sizes) => {
    const [w, l, h] = [pick(sizes, "width"), pick(sizes, "length"), pick(sizes, "height")];
    kit.box("tape", [w, l, h], [0, 0, h / 2]);
  },
  fuse_clip: fuseClip,
  fuse_holder: fuseHolder,
  gearmotor_25d: gearmotor,
  half_breadboard: breadboard,
  header_socket: socketStrip,
  hex_standoff: standoff,
  lever_switch: leverSwitch,
  lipo_2s_xt60: lipo,
  lock_nut: (kit, sizes) => {
    nut(kit, sizes, true);
  },
  micro_gearmotor: microGearmotor,
  miter_gear_20: miterGear,
  mpu6050_board: mpu6050,
  nut: (kit, sizes) => {
    nut(kit, sizes, false);
  },
  o_ring: (kit, sizes) => {
    const [ring, section] = [pick(sizes, "ring_radius"), pick(sizes, "section_radius")];
    kit.add("rubber", new TorusGeometry(ring, section, 16, 96));
  },
  ph_header_3: phHeader,
  pigtail_fuse: (kit, sizes) => {
    cartridge(kit, sizes, "glass");
    const end = pick(sizes, "length") / 2;
    for (const side of [-1, 1]) kit.bar("wireWhite", 0.8, 14, [0, side * (end + 7), 0], "y", 12);
  },
  pin_strip: (kit, sizes) => {
    const length = pick(sizes, "length");
    pins(kit, 0, row(Math.max(1, Math.round(length / PITCH))));
  },
  plain_block: (kit, sizes) => {
    const [w, l, h] = [pick(sizes, "width"), pick(sizes, "length"), pick(sizes, "height")];
    kit.box("ash", [w, l, h], [0, 0, h / 2]);
  },
  plain_cylinder: (kit, sizes) => {
    const [r, h] = [pick(sizes, "radius"), pick(sizes, "height")];
    kit.turned("ash", [[0, 0], [r, 0], [r, h], [0, h]]); // prettier-ignore
  },
  push_on_ring: pushRing,
  resistor: (kit, _, ohm) => {
    resistor(kit, ohm);
  },
  round_cell: cell,
  screw_button: (kit, sizes) => {
    screw(kit, sizes, "button");
  },
  screw_set: (kit, sizes) => {
    screw(kit, sizes, "none");
  },
  screw_socket: (kit, sizes) => {
    screw(kit, sizes, "socket");
  },
  screw_socket_m2: smallScrew,
  shaft_collar: collar,
  shaft_with_flat: shaft,
  sharp_ir_sensor: sharp,
  slide_switch_board: slideSwitch,
  strap,
  tb6612_carrier: driver,
  washer,
  xt60_holes: (kit) => {
    xt60(kit, [0, 0, 0], 1, "holes");
  },
  xt60_socket: (kit) => {
    xt60(kit, [0, 0, 0], 1, "pins");
  },
};

/** Where a part is seen from in its small picture. */
export const PART_VIEW: Vec3 = [0.75, -0.95, 0.8];
/** The parts whose telling side is another: what is known by its mouth is seen into it. */
const VIEW: Readonly<Partial<Record<Drawing, Vec3>>> = {
  xt60_holes: [0.45, 1.4, 0.45],
  xt60_socket: [0.45, 1.4, 0.45],
};
/** Where the small picture of ``name`` is taken from; none is a maker's model or a print. */
export function partView(name: Drawing | null): Vec3 {
  return (name === null ? undefined : VIEW[name]) ?? PART_VIEW;
}

/** The pieces of one drawn part, in its own frame; ``ohm`` is what a resistor's rings say. */
export function draw(name: Drawing, sizes: Sizes, ohm: number | null = null): readonly Piece[] {
  if (name === "resistor" && ohm === null) throw new Error("a resistor is drawn for a value");
  const kit = new Kit();
  DRAW[name](kit, sizes, ohm ?? 0);
  return kit.done();
}
