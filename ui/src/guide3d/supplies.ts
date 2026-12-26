/**
 * The tools and supplies a guide asks for, as general drawings: what kind of thing to look for,
 * and no maker's own model. They are pictures only. None has a place in a build, so their sizes
 * are only near enough to be known by, in millimetres, z up.
 */
import {
  type BufferGeometry,
  CylinderGeometry,
  ExtrudeGeometry,
  Matrix4,
  Shape,
  TubeGeometry,
  CatmullRomCurve3,
  Vector3,
} from "three";

import type { Supply, Vec3 } from "../api/buildGuide";
import { Kit, outline, type Piece, rounded } from "./kit";
import type { FinishName } from "./materials";

/** Upright, facing the reader: a face drawn in x and y stands up, its top towards z. */
const UPRIGHT: Vec3 = [Math.PI / 2, 0, 0];

function disc(radius: number): Shape {
  const s = new Shape();
  s.absarc(0, 0, radius, 0, 2 * Math.PI, false);
  return s;
}

/** Move every corner of ``geometry`` by ``to``. */
function bent(
  geometry: BufferGeometry,
  to: (x: number, y: number, z: number) => Vec3,
): BufferGeometry {
  const flat = geometry.index === null ? geometry : geometry.toNonIndexed();
  const at = flat.getAttribute("position");
  for (let i = 0; i < at.count; i++) at.setXYZ(i, ...to(at.getX(i), at.getY(i), at.getZ(i)));
  flat.computeVertexNormals();
  return flat;
}

/** A coil of ``turns`` about z, from ``low`` to ``high``. */
function coil(radius: number, low: number, high: number, turns: number): readonly Vec3[] {
  const n = Math.round(turns * 12);
  return Array.from({ length: n + 1 }, (_, i): Vec3 => {
    const a = (i / 12) * 2 * Math.PI;
    return [radius * Math.cos(a), radius * Math.sin(a), low + ((high - low) * i) / n];
  });
}

function batteryBag(kit: Kit): void {
  // A stiff foil bag, its flap closed over the front, with the sign of a flame.
  kit.plate("foil", rounded(150, 105, 8), 38, [0, 19, 52], { turn: UPRIGHT, bevel: 7 });
  kit.plate("foil", outline([[-73, 0], [73, 0], [66, -34], [-66, -34]]), 5, [0, -17, 103], { turn: UPRIGHT, bevel: 1.5 }); // prettier-ignore
  kit.box("plastic", [118, 1.4, 9], [0, -22.6, 76]);
  kit.wire("plastic", [[-30, 0, 102], [-26, 0, 122], [0, 0, 128], [26, 0, 122], [30, 0, 102]], 3.4); // prettier-ignore
  const flame = new Shape();
  flame.moveTo(0, -20);
  flame.bezierCurveTo(-20, -20, -20, 2, -8, 10);
  flame.bezierCurveTo(-6, 4, -3, 4, -2, 4);
  flame.bezierCurveTo(-4, 14, 2, 22, 8, 26);
  flame.bezierCurveTo(7, 16, 18, 10, 18, -4);
  flame.bezierCurveTo(18, -14, 10, -20, 0, -20);
  kit.plate("wireOrange", flame, 1.6, [0, -19, 38], { turn: UPRIGHT });
  const heart = new Shape();
  heart.moveTo(1, -17);
  heart.bezierCurveTo(-9, -17, -8, -6, 0, 3);
  heart.bezierCurveTo(9, -5, 11, -17, 1, -17);
  kit.plate("wireYellow", heart, 1, [0, -20.6, 38], { turn: UPRIGHT });
}

function batteryCharger(kit: Kit): void {
  kit.plate("plastic", rounded(118, 78, 8), 30, [0, 0, 0], { bevel: 2.5 });
  kit.plate("darkSteel", rounded(108, 68, 5), 1, [0, 0, 29.6]);
  kit.box("screen", [66, 26, 1], [-14, 13, 31]);
  kit.print("BALANCE\n8.4 V", 60, 22, [-14, 13, 31.6], [0, 0, 0], "ink");
  for (const x of [-38, -14, 10])
    kit.plate("ash", rounded(17, 11, 3), 3, [x, -17, 30], { bevel: 0.8 });
  kit.plate("lamp", rounded(17, 11, 3), 3, [38, -17, 30], { bevel: 0.8 });
  // The white balance sockets, and the thick red and black lead with its yellow plug.
  for (const y of [4, 20]) kit.box("nylonPale", [14, 11, 8], [38, y, 32]);
  for (const y of [4, 20])
    for (const x of [-4, 0, 4]) kit.box("hole", [2, 2, 0.3], [38 + x, y, 36.1]);
  kit.wire("wireRed", [[-20, -38, 15], [-20, -56, 13], [0, -72, 6], [26, -76, 6]], 3); // prettier-ignore
  kit.wire("wireBlack", [[-34, -38, 15], [-34, -60, 13], [-6, -84, 6], [26, -84, 6]], 3); // prettier-ignore
  kit.box("xt60", [26, 18, 10], [38, -80, 6]);
}

function contactGlue(kit: Kit): void {
  // A metal tube: round at its shoulder, pressed flat at its end, its cap off to one side.
  const body = bent(
    new CylinderGeometry(17, 17, 110, 48, 12, false).applyMatrix4(
      new Matrix4().makeRotationX(Math.PI / 2),
    ),
    (x, y, z) => {
      const t = (z + 55) / 110;
      return [x * (1.24 - 0.24 * t), y * (0.07 + 0.93 * Math.sqrt(t)), z];
    },
  );
  const lie: Vec3 = [Math.PI / 2, 0, 0];
  kit.add("wireYellow", body, [0, 0, 17], lie);
  kit.box("tin", [43, 7, 4], [0, 57, 17]);
  kit.turned("tin", [[17, 0], [16.4, 2], [7, 8], [6, 9], [6, 20], [3, 21], [2.4, 27], [0, 27]], [0, -55, 17], "y"); // prettier-ignore
  kit.turned("wireRed", [[0, 0], [9.5, 0], [9.5, 15], [8, 18], [0, 18]], [27, -62, 0], "z"); // prettier-ignore
  for (let i = 0; i < 18; i++) {
    const a = (i / 18) * 2 * Math.PI;
    kit.box("wireRed", [1, 1.6, 13], [27 + 9.5 * Math.cos(a), -62 + 9.5 * Math.sin(a), 7], [0, 0, a]); // prettier-ignore
  }
  // The label lies on the near side and follows the tube's slope down to its flat end.
  kit.print("GLUE", 48, 14, [13.2, -8, 28.9], [-0.09, 0.53, Math.PI / 2], "ink");
}

function drillBit(kit: Kit): void {
  // Two flutes wound round the bit, its point, and the smooth shank a drill holds.
  const [radius, fluted, turns] = [6, 78, 2.6];
  const lobes = Array.from({ length: 48 }, (_, i): [number, number] => {
    const a = (i / 48) * 2 * Math.PI;
    const r = radius * (0.42 + 0.58 * Math.abs(Math.cos(a)) ** 0.45);
    return [r * Math.cos(a), r * Math.sin(a)];
  });
  const twisted = bent(
    new ExtrudeGeometry(outline(lobes), { depth: fluted, steps: 90, bevelEnabled: false }),
    (x, y, z) => {
      const a = (z / fluted) * turns * 2 * Math.PI;
      const thin = Math.min(1, (z + 0.4) / 5);
      return [(x * Math.cos(a) - y * Math.sin(a)) * thin, (x * Math.sin(a) + y * Math.cos(a)) * thin, z]; // prettier-ignore
    },
  );
  const lie: Vec3 = [0, Math.PI / 2, 0];
  kit.add("steel", twisted, [-60, 0, radius], lie);
  kit.bar("steel", radius, 46, [41, 0, radius], "x", 40);
  kit.bar("darkSteel", radius + 0.05, 1, [20, 0, radius], "x", 40);
}

/** A reel standing on its rim: two flanges with their openings, and what is wound between. */
function reel(
  kit: Kit,
  [flange, wound, wide]: readonly [number, number, number],
  sides: FinishName,
  winding: FinishName,
  at: Vec3 = [0, 0, 0],
): void {
  const [x, y, z] = at;
  const spokes = Array.from({ length: 5 }, (_, i) => {
    const a = (i / 5) * 2 * Math.PI + 0.3;
    return { x: flange * 0.6 * Math.cos(a), y: flange * 0.6 * Math.sin(a), r: flange * 0.17 };
  });
  const holes = [{ x: 0, y: 0, r: flange * 0.24 }, ...spokes];
  for (const way of [wide / 2, -wide / 2 + flange * 0.05])
    kit.plate(sides, disc(flange), flange * 0.05, [x, y + way, z + flange], {
      holes,
      turn: UPRIGHT,
      curve: 40,
    });
  // Round upon round of it: a ripple across the winding.
  const [turns, half] = [Math.max(5, Math.round(wide / (flange * 0.07))), wide / 2 - flange * 0.05];
  const profile: [number, number][] = [[flange * 0.26, -half]];
  for (let i = 0; i < turns; i++) {
    const low = -half + (2 * half * i) / turns;
    profile.push([wound - flange * 0.02, low], [wound, low + half / turns]);
  }
  profile.push([wound - flange * 0.02, half], [flange * 0.26, half]);
  kit.turned(winding, profile, [x, y, z + flange], "y", 64);
}

function filament(kit: Kit): void {
  reel(kit, [100, 84, 62], "darkPlastic", "wireOrange");
  kit.wire("wireOrange", [[-20, -8, 182], [40, -10, 196], [88, -14, 176], [118, -20, 128], [112, -26, 96]], 2.6); // prettier-ignore
}

function solder(kit: Kit): void {
  reel(kit, [30, 23, 40], "nylon", "tin");
  kit.wire("tin", [[0, -6, 53], [22, -8, 58], [40, -12, 48], [48, -18, 24], [44, -30, 8], [28, -44, 3]], 1.5); // prettier-ignore
}

/**
 * Ceramic ones, white and not clear. A guide's data names no kind, and of the two this is the
 * one to be led to by a picture: it breaks a battery's short circuit, where a glass one may not.
 */
function fuses(kit: Kit): void {
  [-13, 0, 13].forEach((y, i) => {
    const x = (i - 1) * 4;
    kit.bar("nylonPale", 4.6, 28, [x, y, 5], "x", 36);
    for (const side of [-1, 1]) {
      kit.bar("tin", 5, 9, [x + side * 17, y, 5], "x", 36);
      kit.bar("darkSteel", 5.05, 0.5, [x + side * 13.6, y, 5], "x", 36);
    }
  });
}

function hexKeys(kit: Kit): void {
  const keys = [
    [62, 24, 3.6],
    [50, 20, 2.7],
    [40, 16, 2],
  ] as const;
  keys.forEach(([long, short, r], i) => {
    const y = i * 17 - 16;
    const bend = 6;
    const line = new CatmullRomCurve3(
      [
        [-long, y, r],
        [0, y, r],
        [bend * 0.75, y + bend * 0.25, r],
        [bend, y + bend, r],
        [bend, y + short, r],
      ].map(([x = 0, yy = 0, z = 0]) => new Vector3(x - i * 9 + 24, yy, z)),
      false,
      "catmullrom",
      0.1,
    );
    kit.add("darkSteel", new TubeGeometry(line, 60, r, 6));
  });
}

function laptop(kit: Kit): void {
  kit.plate("aluminium", rounded(220, 150, 10), 9, [0, 0, 0], { bevel: 2 });
  kit.box("plastic", [186, 66, 0.8], [0, 22, 9.2]);
  for (let line = 0; line < 4; line++)
    for (let i = 0; i < 11; i++)
      kit.box("darkPlastic", [13.6, 13, 1.6], [-84 + i * 16.8, 47 - line * 16, 10]);
  kit.box("foil", [66, 38, 0.6], [0, -43, 9.2]);
  // The screen leans back a little, a program's lines on it.
  const lean = 0.3;
  const on = (x: number, up: number, out: number): Vec3 => [
    x,
    76 + up * Math.sin(lean) - out * Math.cos(lean),
    8 + up * Math.cos(lean) + out * Math.sin(lean),
  ];
  const back: Vec3 = [Math.PI / 2 - lean, 0, 0];
  kit.plate("aluminium", rounded(220, 146, 8), 5, on(0, 74, 0), { turn: back, bevel: 1.4 });
  kit.box("plastic", [208, 134, 1], on(0, 75, 5.2), back);
  kit.box("screenBlue", [200, 124, 1], on(0, 76, 5.8), back);
  const colours = ["wireYellow", "silk", "silk", "wireGreen", "silk", "silk"] as const;
  [96, 62, 118, 80, 48, 104].forEach((long, i) => {
    const colour = colours[i] ?? "silk";
    kit.box(colour, [long, 7, 1], on(-86 + long / 2 + (i % 3) * 12, 122 - i * 17, 6.4), back);
  });
}

function microUsbCable(kit: Kit): void {
  kit.wire(
    "wireBlack",
    [[-34, -26, 4], [-10, -30, 3], [26, -26, 3], [40, 0, 3], [22, 24, 3], [-14, 26, 3], [-36, 10, 4], [-24, -10, 7], [10, -12, 7], [24, 4, 7], [8, 14, 7], [-18, 12, 8], [-44, 20, 5], [-52, 26, 4]], // prettier-ignore
    2,
  );
  // The wide plug for the computer, and the small one with its two hooks for the board.
  kit.plate("darkPlastic", rounded(24, 15, 3), 8, [-46, -26, 0], { bevel: 1.2 });
  kit.box("tin", [19, 12, 4.6], [-67, -26, 4]);
  kit.box("hole", [0.3, 10.6, 3.2], [-76.55, -26, 4]);
  for (const y of [-3, 3]) kit.box("hole", [3, 2.4, 0.3], [-69, -26 + y, 6.25]);
  kit.plate("darkPlastic", rounded(20, 11, 2.5), 7, [-61, 28, 0], { bevel: 1.2 });
  kit.plate("tin", outline([[-3.6, -0.9], [-2.6, -1.6], [2.6, -1.6], [3.6, -0.9], [3.6, 1], [-3.6, 1]]), 8, [-70.5, 28, 3.6], { turn: [0, -Math.PI / 2, 0] }); // prettier-ignore
}

/** The dial's places, in degrees from the top, clockwise. */
const DIAL = { off: 0, volts: -60, beep: 60 } as const;

/** A multimeter that is off, set to volts with nothing measured yet, or set to the sound it makes
 * where two points are joined. It never shows a value that a reader could take for their own. */
function multimeter(kit: Kit, set: keyof typeof DIAL): void {
  kit.plate("wireYellow", rounded(76, 146, 12), 24, [0, 0, 0], { bevel: 3 });
  kit.plate("darkPlastic", rounded(64, 132, 8), 3, [0, 0, 22.6], { bevel: 0.6 });
  kit.plate("screen", rounded(52, 27, 3), 1, [0, 46, 25.4]);
  if (set === "volts") kit.print("--.-- V", 46, 21, [0, 46, 26.6], [0, 0, 0], "ink");
  if (set === "beep") sounding(kit, [-3, 46, 26.4], 1);
  // The dial with its mark, the settings round it, and the three sockets.
  kit.bar("plastic", 18, 7, [0, -4, 28], "z", 48);
  const turned = -DIAL[set] * (Math.PI / 180);
  kit.box("ash", [7, 34, 5], [0, -4, 33], [0, 0, turned]);
  kit.box("silk", [2, 9, 0.6], [-11.5 * Math.sin(turned), -4 + 11.5 * Math.cos(turned), 35.7], [0, 0, turned]); // prettier-ignore
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * 2 * Math.PI;
    const mark = i % 4 === 0 ? "wireRed" : "silk";
    kit.box(mark, [4.4, 1.6, 0.5], [24.6 * Math.cos(a), -4 + 24.6 * Math.sin(a), 25.6], [0, 0, a]); // prettier-ignore
  }
  for (const [x, ring] of [
    [-20, "silk"],
    [0, "wireBlack"],
    [20, "wireRed"],
  ] as const) {
    kit.bar(ring, 6.2, 1, [x, -50, 26], "z", 28);
    kit.bar("hole", 3.4, 0.4, [x, -50, 26.5], "z", 24);
  }
  // The two leads, plugged in, with their points.
  for (const [colour, x, side] of [
    ["wireBlack", 0, -1],
    ["wireRed", 20, 1],
  ] as const) {
    kit.bar(colour, 4.4, 15, [x, -50, 33], "z", 24);
    kit.wire(colour, [[x, -50, 40], [x + side * 8, -62, 44], [side * 44, -76, 16], [side * 62, -44, 5], [side * 62, -6, 5]], 2.2); // prettier-ignore
    kit.turned(colour, [[0, 0], [3, 0], [4.8, 5], [4.4, 44], [6.6, 46], [6.6, 49], [3.2, 50], [2, 60]], [side * 62, -8, 6], "y", 24); // prettier-ignore
    kit.turned(
      "steel",
      [
        [1.4, 0],
        [1.4, 13],
        [0, 18],
      ],
      [side * 62, 51, 6],
      "y",
      16,
    );
  }
}

/** The sign of a sound: a small loudspeaker and the waves that leave it. */
function sounding(kit: Kit, [x, y, z]: Vec3, size: number): void {
  const at = (px: number, py: number): [number, number] => [px * size, py * size];
  kit.plate("ink", outline([at(-13, -3.5), at(-8, -3.5), at(-1, -9), at(-1, 9), at(-8, 3.5), at(-13, 3.5)]), 0.5, [x, y, z]); // prettier-ignore
  for (const radius of [6, 11, 16]) {
    const wave = Array.from({ length: 9 }, (_, i): Vec3 => {
      const angle = ((i / 8) * 100 - 50) * (Math.PI / 180);
      return [
        x + radius * size * Math.cos(angle),
        y + radius * size * Math.sin(angle) * 0.75,
        z + 0.3,
      ];
    });
    kit.wire("ink", wave, 0.8 * size);
  }
}

function pliers(kit: Kit): void {
  // Closed long jaws, a round joint, and two handles that part below it.
  for (const side of [-1, 1]) {
    kit.plate("steel", outline([[side * 0.35, 78], [side * 2.6, 78], [side * 8.6, 26], [side * 10, 6], [side * 3, -6], [side * 0.35, 6]]), 8, [0, 0, 1], { bevel: 0.9 }); // prettier-ignore
    kit.wire(
      "wireRed",
      [[side * 5, -2, 5], [side * 10, -18, 5], [side * 17, -42, 5], [side * 17, -70, 5], [side * 11, -92, 5]], // prettier-ignore
      5.4,
    );
  }
  for (let i = 0; i < 9; i++) kit.box("darkSteel", [4.6, 0.7, 0.2], [0, 74 - i * 3.4, 9.05]);
  kit.bar("steel", 11, 9, [0, 2, 5], "z", 40);
  kit.bar("darkSteel", 4.4, 1, [0, 2, 9.8], "z", 28);
}

function printer(kit: Kit): void {
  // A frame over a bed that slides, a nozzle on its bar, and a small part being made.
  kit.plate("darkPlastic", rounded(210, 190, 8), 24, [0, 0, 0], { bevel: 2 });
  kit.box("aluminium", [30, 230, 10], [0, 0, 30]);
  kit.box("plastic", [170, 170, 5], [0, -8, 40]);
  kit.box("ash", [160, 160, 1], [0, -8, 43]);
  for (const x of [-104, 104]) kit.box("aluminium", [16, 20, 240], [x, 40, 122]);
  kit.box("aluminium", [224, 20, 16], [0, 40, 250]);
  kit.box("darkSteel", [208, 10, 14], [0, 26, 130]);
  kit.box("wireOrange", [44, 28, 46], [14, 10, 130]);
  kit.bar("plastic", 13, 2, [14, -5, 134], "y", 32);
  kit.turned(
    "brass",
    [
      [0, 0],
      [2.4, 0],
      [8, 9],
      [8, 14],
      [0, 14],
    ],
    [14, 8, 92],
    "z",
    20,
  );
  kit.wire(
    "wireOrange",
    [
      [14, 10, 152],
      [20, 24, 210],
      [50, 34, 272],
      [84, 40, 280],
    ],
    2,
  );
  kit.box("wireOrange", [64, 46, 16], [14, 4, 51]);
  kit.box("wireOrange", [14, 46, 30], [-11, 4, 74]);
  kit.box("wireOrange", [14, 46, 30], [39, 4, 74]);
  kit.box("screen", [40, 2, 13], [64, -96, 13]);
}

function sensorCable(kit: Kit): void {
  kit.box("nylonPale", [15, 13, 8], [-52, 0, 5]);
  kit.box("nylonPale", [5, 9, 2], [-54, 0, 9.6]);
  for (const y of [-3.6, 0, 3.6]) kit.box("hole", [0.4, 2, 3], [-59.6, y, 5]);
  (["wireRed", "wireBlack", "wireWhite"] as const).forEach((colour, i) => {
    const s = 1 - i;
    kit.wire(
      colour,
      [[-46, s * 3.6, 5], [-30, s * 3.8, 5], [-10, 8 + s * 4, 4], [14, 2 + s * 4.4, 4], [32, s * 9, 4], [50, s * 15, 4]], // prettier-ignore
      1.7,
    );
    const [x, y] = [50, s * 15];
    kit.wire("copper", [[x - 1, y - s * 0.35, 4], [x + 5, y + s * 2, 4], [x + 10, y + s * 3.6, 4]], 0.95); // prettier-ignore
  });
}

function solderingIron(kit: Kit): void {
  // The stand: a heavy foot with a wet sponge, and a steel spiral that holds the hot iron.
  kit.plate("darkPlastic", rounded(130, 70, 8), 12, [0, 0, 0], { bevel: 2 });
  kit.box("wireYellow", [44, 44, 9], [-34, 0, 14]);
  kit.box("darkSteel", [6, 6, 34], [28, 0, 26]);
  const lean: Vec3 = [0, -0.85, 0];
  const turn = new Matrix4().makeRotationY(-0.85).setPosition(28, 0, 46);
  const at = (p: Vec3): Vec3 => {
    const v = new Vector3(...p).applyMatrix4(turn);
    return [v.x, v.y, v.z];
  };
  kit.wire("steel", coil(13, -34, 26, 6).map(at), 1.7);
  // The iron itself: its point down in the spiral, its handle and lead up and out.
  const iron = (finish: FinishName, r: number, low: number, high: number) =>
    kit.add(
      finish,
      new CylinderGeometry(r, r, high - low, 28).applyMatrix4(
        new Matrix4().makeRotationX(Math.PI / 2),
      ),
      at([0, 0, (low + high) / 2]),
      lean,
    );
  iron("steel", 4.2, -26, 34);
  iron("copper", 2.4, -36, -26);
  iron("darkSteel", 8.6, 32, 38);
  iron("nylon", 8, 38, 112);
  iron("wireBlack", 9.6, 38, 56);
  iron("wireBlack", 5, 112, 124);
  kit.wire("wireBlack", [at([0, 0, 122]), at([0, 0, 140]), [-96, 20, 112], [-100, 44, 60], [-70, 58, 6], [-20, 62, 4]], 3); // prettier-ignore
}

/** One open end of a spanner: a round head with a slot as wide as the nut's flats. */
function jaw(radius: number, flats: number): Shape {
  const s = new Shape();
  const half = flats / 2;
  const a = Math.asin(half / radius);
  s.absarc(0, 0, radius, a, 2 * Math.PI - a, false);
  s.lineTo(-radius * 0.1, -half);
  s.lineTo(-radius * 0.38, 0);
  s.lineTo(-radius * 0.1, half);
  return s;
}

function spanner(kit: Kit): void {
  kit.plate("steel", rounded(96, 13, 4), 5, [0, 0, 0.8], { bevel: 1 });
  kit.plate("steel", jaw(16, 15), 6.4, [56, 3, 0], { bevel: 0.9, turn: [0, 0, 0.26] });
  kit.plate("steel", jaw(13.4, 12), 6.4, [-54, -3, 0], { bevel: 0.9, turn: [0, 0, Math.PI + 0.26] }); // prettier-ignore
  kit.box("darkSteel", [54, 5, 0.3], [0, 0, 5.9]);
}

function wireSpools(kit: Kit): void {
  const colours = ["wireRed", "wireBlack", "wireYellow", "wireGreen", "wireBlue"] as const;
  colours.forEach((colour, i) => {
    const at: Vec3 = i < 3 ? [(i - 1) * 48, 0, 0] : [(i - 3.5) * 48, 0, 41];
    reel(kit, [23, 19, 34], "foil", colour, at);
  });
  kit.wire("wireRed", [[-48, -4, 42], [-66, -12, 34], [-74, -20, 12], [-62, -36, 3], [-40, -42, 3]], 2.2); // prettier-ignore
}

/** A roll of tape, its loose end hanging down in front. */
function tape(kit: Kit): void {
  kit.plate("nylonPale", disc(46), 24, [0, 12, 46], {
    holes: [{ x: 0, y: 0, r: 27 }],
    turn: UPRIGHT,
    curve: 48,
    bevel: 0.6,
  });
  kit.plate("wireOrange", disc(27.5), 25, [0, 12.5, 46], {
    holes: [{ x: 0, y: 0, r: 24 }],
    turn: UPRIGHT,
    curve: 48,
  });
  kit.box("nylonPale", [2, 24, 44], [45.4, 0, 24]);
  kit.box("nylonPale", [38, 24, 1.6], [64, 0, 1]);
}

/** A strap that closes on itself: a loop standing on its edge, and its loose end. */
function strap(kit: Kit): void {
  const loop = Array.from({ length: 37 }, (_, i): readonly [number, number] => {
    const a = (i / 36) * 2 * Math.PI;
    return [38 * Math.cos(a), 26 * Math.sin(a)];
  });
  loop.slice(1).forEach(([x, y], i) => {
    const [px, py] = loop[i] ?? [x, y];
    const long = Math.hypot(x - px, y - py) + 0.6;
    kit.plate("plastic", rounded(long, 2, 0.4), 20, [(x + px) / 2, (y + py) / 2, 0], {
      turn: [0, 0, Math.atan2(y - py, x - px)],
    });
  });
  kit.plate("plastic", rounded(62, 2, 0.4), 20, [26, -27.4, 0], { turn: [0, 0, -0.06] });
  kit.plate("ash", rounded(26, 1, 0.3), 18, [42, -29.8, 1], { turn: [0, 0, -0.06] });
}

/** A stack of two flat sheets, one turned a little on the other. */
function metalSheet(kit: Kit): void {
  kit.plate("aluminium", rounded(120, 72, 1), 1.5);
  kit.plate("aluminium", rounded(120, 72, 1), 1.5, [4, 3, 1.8], { turn: [0, 0, 0.09] });
}

const DRAW: Readonly<Record<Supply, (kit: Kit) => void>> = {
  battery_bag: batteryBag,
  battery_charger: batteryCharger,
  contact_glue: contactGlue,
  drill_bit: drillBit,
  filament,
  fuses,
  hex_keys: hexKeys,
  laptop,
  metal_sheet: metalSheet,
  micro_usb_cable: microUsbCable,
  multimeter: (kit) => {
    multimeter(kit, "off");
  },
  multimeter_beep: (kit) => {
    multimeter(kit, "beep");
  },
  multimeter_volts: (kit) => {
    multimeter(kit, "volts");
  },
  pliers,
  printer,
  sensor_cable: sensorCable,
  solder,
  soldering_iron: solderingIron,
  spanner,
  strap,
  tape,
  wire_spools: wireSpools,
};

/** Where each is seen from: what lies flat from above, along its length. */
const FLAT: Vec3 = [-0.25, -0.75, 1.1];
const METER: Vec3 = [0.15, -0.7, 1.2];
export const SUPPLY_VIEW: Readonly<Partial<Record<Supply, Vec3>>> = {
  battery_bag: [0.45, -1, 0.35],
  battery_charger: [0.35, -0.8, 1],
  contact_glue: [1.1, -0.25, 0.9],
  drill_bit: [0.35, -0.9, 0.9],
  filament: [0.8, -1, 0.3],
  fuses: [0.4, -0.8, 1],
  hex_keys: FLAT,
  laptop: [0.45, -1, 0.7],
  metal_sheet: [0.35, -0.9, 0.9],
  micro_usb_cable: [0.1, -0.7, 1.1],
  multimeter: METER,
  multimeter_beep: METER,
  multimeter_volts: METER,
  pliers: [1.2, 0.35, 1.3],
  printer: [0.6, -1, 0.45],
  sensor_cable: FLAT,
  solder: [0.8, -1, 0.4],
  soldering_iron: [0.25, -1, 0.5],
  spanner: FLAT,
  strap: [0.45, -1, 0.7],
  tape: [0.8, -1, 0.5],
  wire_spools: [0.45, -1, 0.35],
};

/** The pieces of one tool or supply. */
export function drawSupply(name: Supply): readonly Piece[] {
  const kit = new Kit();
  DRAW[name](kit);
  return kit.done();
}
