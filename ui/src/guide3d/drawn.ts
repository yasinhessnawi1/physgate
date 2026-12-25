/**
 * The bought parts as the app draws them, from the dimensions their makers publish: the shape
 * people hold in their hands, in its real colours, with its chips, holes, pins and plugs. Shown
 * wherever the maker's own 3D model has not been added, and labelled so.
 *
 * Each is drawn in its part's own frame, the frame the guide's own space for it is given in, so a
 * drawing and a maker's model stand in the same place. Millimetres, z up.
 */
import { RingGeometry, Shape, TorusGeometry } from "three";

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
  for (const [side, colour] of [
    [-1, "wireBlack"],
    [1, "wireRed"],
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

/** The five-sided face of an XT60, smaller all round by ``inside``. */
function xt60Face(inside = 0): Shape {
  const [x, y, cut] = [8 - inside, 4 - inside, 2.5 - inside * 0.6];
  return outline([[-x, -y], [x - cut, -y], [x, -y + cut], [x, y - cut], [x - cut, y], [-x, y]]); // prettier-ignore
}

/**
 * Half of an XT60 pair about ``at``, its mouth towards ``way`` along y. A battery has the half
 * with two holes, so nothing can touch its live metal. What takes the power has the two pins.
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

const DRAW: Readonly<Record<Drawing, (kit: Kit, sizes: Sizes, ohm: number) => void>> = {
  arduino_micro: arduinoMicro,
  capacitor,
  foam_pad: foamPad,
  foam_tape: (kit, sizes) => {
    const [w, l, h] = [pick(sizes, "width"), pick(sizes, "length"), pick(sizes, "height")];
    kit.box("tape", [w, l, h], [0, 0, h / 2]);
  },
  fuse_holder: fuseHolder,
  gearmotor_25d: gearmotor,
  half_breadboard: breadboard,
  header_socket: socketStrip,
  lipo_2s_xt60: lipo,
  lock_nut: (kit, sizes) => {
    nut(kit, sizes, true);
  },
  mpu6050_board: mpu6050,
  nut: (kit, sizes) => {
    nut(kit, sizes, false);
  },
  o_ring: (kit, sizes) => {
    const [ring, section] = [pick(sizes, "ring_radius"), pick(sizes, "section_radius")];
    kit.add("rubber", new TorusGeometry(ring, section, 16, 96));
  },
  pin_strip: (kit, sizes) => {
    const length = pick(sizes, "length");
    pins(kit, 0, row(Math.max(1, Math.round(length / PITCH))));
  },
  plain_block: (kit, sizes) => {
    const [w, l, h] = [pick(sizes, "width"), pick(sizes, "length"), pick(sizes, "height")];
    kit.box("ash", [w, l, h], [0, 0, h / 2]);
  },
  resistor: (kit, _, ohm) => {
    resistor(kit, ohm);
  },
  screw_button: (kit, sizes) => {
    screw(kit, sizes, "button");
  },
  screw_set: (kit, sizes) => {
    screw(kit, sizes, "none");
  },
  screw_socket: (kit, sizes) => {
    screw(kit, sizes, "socket");
  },
  sharp_ir_sensor: sharp,
  slide_switch_board: slideSwitch,
  strap,
  tb6612_carrier: driver,
  washer,
  xt60_socket: (kit) => {
    xt60(kit, [0, 0, 0], 1, "pins");
  },
};

/** Where a part is seen from in its small picture. */
export const PART_VIEW: Vec3 = [0.75, -0.95, 0.8];
/** The parts whose telling side is another: what is known by its mouth is seen into it. */
const VIEW: Readonly<Partial<Record<Drawing, Vec3>>> = {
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
