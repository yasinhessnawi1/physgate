/**
 * The small set of shapes the drawn parts are built from: boxes, turned profiles, plates with
 * real holes, wires, and printed words. A drawing collects shapes by finish; :func:`Kit.done`
 * joins those of one finish into one mesh, so a board with two hundred pads is a few draws.
 *
 * Lengths are millimetres, z up, in the part's own frame.
 */
import {
  BoxGeometry,
  type BufferGeometry,
  CanvasTexture,
  CatmullRomCurve3,
  CylinderGeometry,
  ExtrudeGeometry,
  LatheGeometry,
  Matrix4,
  Path,
  PlaneGeometry,
  Quaternion,
  Euler,
  RingGeometry,
  Shape,
  SRGBColorSpace,
  type Texture,
  TubeGeometry,
  Vector2,
  Vector3,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

import type { Vec3 } from "../api/buildGuide";
import { css, FINISHES, type FinishName } from "./materials";

/** Joined shapes of one finish, or a printed word on its own little plane. */
export interface Piece {
  readonly geometry: BufferGeometry;
  readonly finish: FinishName;
  readonly print: Texture | null;
}

export interface Hole {
  readonly x: number;
  readonly y: number;
  readonly r: number;
}

/** Which way a turned shape's own z points. */
export type Axis = "x" | "y" | "z";
const TURN: Readonly<Record<Axis, Vec3>> = {
  x: [0, Math.PI / 2, 0],
  y: [-Math.PI / 2, 0, 0],
  z: [0, 0, 0],
};
const quarter = new Matrix4().makeRotationX(Math.PI / 2);

function plain(given: BufferGeometry): BufferGeometry {
  const flat = given.index === null ? given : given.toNonIndexed();
  if (flat !== given) given.dispose();
  flat.deleteAttribute("uv");
  return flat;
}

/** An outline with rounded corners about the middle. */
export function rounded(width: number, length: number, corner: number): Shape {
  const [x, y, r] = [width / 2, length / 2, Math.min(corner, width / 2, length / 2)];
  const s = new Shape();
  s.moveTo(-x + r, -y);
  s.lineTo(x - r, -y);
  s.absarc(x - r, -y + r, r, -Math.PI / 2, 0, false);
  s.lineTo(x, y - r);
  s.absarc(x - r, y - r, r, 0, Math.PI / 2, false);
  s.lineTo(-x + r, y);
  s.absarc(-x + r, y - r, r, Math.PI / 2, Math.PI, false);
  s.lineTo(-x, -y + r);
  s.absarc(-x + r, -y + r, r, Math.PI, 1.5 * Math.PI, false);
  return s;
}

/** A straight-sided outline from its corners. */
export function outline(points: readonly (readonly [number, number])[]): Shape {
  return new Shape(points.map(([x, y]) => new Vector2(x, y)));
}

export class Kit {
  private readonly held = new Map<FinishName, BufferGeometry[]>();
  private readonly prints: Piece[] = [];

  add(finish: FinishName, geometry: BufferGeometry, at: Vec3 = [0, 0, 0], turn?: Vec3): this {
    const made = plain(geometry);
    made.applyMatrix4(
      new Matrix4().compose(
        new Vector3(...at),
        new Quaternion().setFromEuler(new Euler(...(turn ?? [0, 0, 0]))),
        new Vector3(1, 1, 1),
      ),
    );
    const list = this.held.get(finish) ?? [];
    list.push(made);
    this.held.set(finish, list);
    return this;
  }

  /** A box of ``size`` whose middle is ``at``. */
  box(finish: FinishName, size: Vec3, at: Vec3, turn?: Vec3): this {
    return this.add(finish, new BoxGeometry(...size), at, turn);
  }

  /** A round bar whose middle is ``at``. */
  bar(
    finish: FinishName,
    radius: number,
    length: number,
    at: Vec3,
    axis: Axis = "z",
    sides = 32,
  ): this {
    const made = new CylinderGeometry(radius, radius, length, sides).applyMatrix4(quarter);
    return this.add(finish, made, at, TURN[axis]);
  }

  /** A profile of radius and height turned about the axis; ``at`` is where its height is 0. */
  turned(
    finish: FinishName,
    profile: readonly (readonly [number, number])[],
    at: Vec3 = [0, 0, 0],
    axis: Axis = "z",
    sides = 32,
  ): this {
    const points = profile.map(([r, h]) => new Vector2(r, h));
    const made = new LatheGeometry(points, sides).applyMatrix4(quarter);
    return this.add(finish, made, at, TURN[axis]);
  }

  /** A plate of ``shape``, ``thick`` tall from ``at`` up, with ``holes`` through it. */
  plate(
    finish: FinishName,
    shape: Shape,
    thick: number,
    at: Vec3 = [0, 0, 0],
    options: {
      readonly holes?: readonly Hole[];
      readonly turn?: Vec3;
      readonly bevel?: number;
      /** Straight pieces in each curve of the outline and of each hole. */
      readonly curve?: number;
    } = {},
  ): this {
    for (const { x, y, r } of options.holes ?? []) {
      const hole = new Path();
      hole.absarc(x, y, r, 0, 2 * Math.PI, true);
      shape.holes.push(hole);
    }
    const bevel = options.bevel ?? 0;
    const made = new ExtrudeGeometry(shape, {
      depth: thick - 2 * bevel,
      curveSegments: options.curve ?? 8,
      bevelEnabled: bevel > 0,
      bevelThickness: bevel,
      bevelSize: bevel,
      bevelOffset: -bevel,
      bevelSegments: 2,
    });
    if (bevel > 0) made.translate(0, 0, bevel);
    return this.add(finish, made, at, options.turn);
  }

  /** The metal ring round each hole, on both faces of a board ``thick`` tall from z = 0. */
  pads(finish: FinishName, holes: readonly Hole[], thick: number, wide = 0.45): this {
    for (const { x, y, r } of holes)
      for (const [z, turn] of [
        [thick + 0.03, 0],
        [-0.03, Math.PI],
      ] as const)
        this.add(finish, new RingGeometry(r, r + wide, 14), [x, y, z], [turn, 0, 0]);
    return this;
  }

  /** A soft wire through ``points``. */
  wire(finish: FinishName, points: readonly Vec3[], radius: number): this {
    const path = new CatmullRomCurve3(
      points.map((p) => new Vector3(...p)),
      false,
      "centripetal",
    );
    return this.add(finish, new TubeGeometry(path, points.length * 10, radius, 10));
  }

  /** Words printed on a face: ``wide`` by ``tall``, lying flat with its top towards y. */
  print(
    words: string,
    wide: number,
    tall: number,
    at: Vec3,
    turn: Vec3 = [0, 0, 0],
    finish: FinishName = "silk",
  ): this {
    const picture = lettered(words, wide, tall, FINISHES[finish].colour);
    if (picture === null) return this;
    const plane = new PlaneGeometry(wide, tall);
    plane.applyMatrix4(
      new Matrix4().compose(
        new Vector3(...at),
        new Quaternion().setFromEuler(new Euler(...turn)),
        new Vector3(1, 1, 1),
      ),
    );
    this.prints.push({ geometry: plane, finish, print: picture });
    return this;
  }

  done(): readonly Piece[] {
    const pieces: Piece[] = [];
    for (const [finish, all] of this.held) {
      // Every shape has a position and a normal and nothing else, so any of them join.
      const joined = mergeGeometries(all);
      for (const one of all) one.dispose();
      pieces.push({ geometry: joined, finish, print: null });
    }
    return [...pieces, ...this.prints];
  }
}

/** Words as a picture with a clear ground, or none where there is no drawing surface. */
function lettered(words: string, wide: number, tall: number, colour: number): Texture | null {
  const canvas = document.createElement("canvas");
  const height = 96;
  canvas.height = height;
  canvas.width = Math.max(16, Math.round((height * wide) / tall));
  const ctx = canvas.getContext("2d");
  if (ctx === null) return null;
  const lines = words.split("\n");
  const size = (height * 0.8) / lines.length;
  ctx.font = `bold ${ctx.font.replace(/^\d+(\.\d+)?px/, `${String(Math.round(size))}px`)}`;
  ctx.fillStyle = css(colour);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  lines.forEach((line, i) => {
    ctx.fillText(line, canvas.width / 2, (height * (i + 0.5)) / lines.length, canvas.width * 0.96);
  });
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

/** The most turns a thread is drawn with; a longer screw is drawn with a coarser one. */
const MOST_TURNS = 240;

/** The screw thread's profile from ``top`` down to ``top - length``: a real 0.5 mm pitch. */
export function threaded(
  radius: number,
  length: number,
  top = 0,
  finest = 0.5,
): readonly (readonly [number, number])[] {
  const pitch = Math.max(finest, length / MOST_TURNS);
  const points: [number, number][] = [
    [0, top - length],
    [radius - 0.45, top - length],
  ];
  for (let z = top - length + pitch / 2; z < top - 0.05; z += pitch) {
    points.push([radius, z]);
    points.push([radius - 0.3, Math.min(z + pitch / 2, top)]);
  }
  points.push([radius - 0.05, top]);
  return points;
}
