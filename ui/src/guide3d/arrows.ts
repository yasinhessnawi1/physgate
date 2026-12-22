/** The arrows drawn over a picture of the build: which way to tip it, or how a wheel turns. */
import {
  Box3,
  type BufferGeometry,
  CatmullRomCurve3,
  ConeGeometry,
  Matrix4,
  Quaternion,
  TubeGeometry,
  Vector3,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

import type { Arrow, Front } from "../api/buildGuide";

const RAD = Math.PI / 180;

/** Up, and the way a build goes and what lies left of it. */
const UP = new Vector3(0, 0, 1);
function ways({ forward }: Pick<Front, "forward">): { ahead: Vector3; left: Vector3 } {
  const sign = forward.startsWith("-") ? -1 : 1;
  const ahead = forward.endsWith("x") ? new Vector3(sign, 0, 0) : new Vector3(0, sign, 0);
  return { ahead, left: UP.clone().cross(ahead) };
}

/** Places on a circle about ``centre``, ``from`` to ``to`` degrees, counted from ``u`` to ``v``. */
function arc(centre: Vector3, u: Vector3, v: Vector3, radius: number, from: number, to: number) {
  const n = 24;
  return Array.from({ length: n + 1 }, (_, i) => {
    const angle = (from + ((to - from) * i) / n) * RAD;
    return centre
      .clone()
      .addScaledVector(u, radius * Math.cos(angle))
      .addScaledVector(v, radius * Math.sin(angle));
  });
}

/** How far ``box`` reaches from its middle along ``way``, one of its own axes. */
const reach = (box: Box3, way: Vector3): number =>
  Math.abs(box.getSize(new Vector3()).dot(way)) / 2;

/**
 * Places along an arrow from its tail to its tip, where the build stands in ``boxes``: the room
 * each placed part takes. The direction comes from what the arrow means and from the front alone.
 */
export function arrowLine(
  arrow: Arrow,
  front: Front | null,
  boxes: ReadonlyMap<string, Box3>,
): readonly Vector3[] {
  const all = new Box3();
  for (const box of boxes.values()) all.union(box);
  const size = all.getSize(new Vector3());
  const middle = all.getCenter(new Vector3());
  const long = size.length() * 0.27;
  if (arrow.kind === "points_at") {
    const box = boxes.get(arrow.at);
    return box === undefined ? [] : pointing(box, all, long);
  }
  if (front === null) return [];
  const { ahead, left } = ways(front);
  switch (arrow.kind) {
    case "tilt_forward": {
      const foot = new Vector3(middle.x, middle.y, all.min.z);
      return arc(foot, UP, ahead, size.z * 1.12, -14, 38);
    }
    case "turn_left":
    case "turn_right": {
      const over = new Vector3(middle.x, middle.y, all.max.z + size.z * 0.1);
      const to = arrow.kind === "turn_left" ? left : left.negate();
      return arc(over, ahead, to, size.length() * 0.3, -60, 90);
    }
    case "drive_forward":
    case "drive_back": {
      const way = arrow.kind === "drive_forward" ? ahead : ahead.negate();
      const low = new Vector3(middle.x, middle.y, all.min.z + size.z * 0.1);
      const start = low.addScaledVector(way, reach(all, way) + long * 0.1);
      return [start, start.clone().addScaledVector(way, long)];
    }
    case "wheel_forward": {
      const box = boxes.get(arrow.wheel);
      if (box === undefined) return [];
      const out = arrow.side === "left" ? left : left.negate();
      const radius = reach(box, UP);
      const centre = box
        .getCenter(new Vector3())
        .addScaledVector(out, reach(box, out) + radius * 0.2);
      return arc(centre, UP, ahead, radius * 1.2, -75, 75);
    }
  }
}

/** To the part in ``box`` from outside the build: from the side it lies nearest, or from above. */
function pointing(box: Box3, all: Box3, long: number): readonly Vector3[] {
  const at = box.getCenter(new Vector3());
  const off = at.clone().sub(all.getCenter(new Vector3()));
  const sides = [
    new Vector3(Math.sign(off.x) || 1, 0, 0),
    new Vector3(0, Math.sign(off.y) || 1, 0),
    UP.clone(),
  ];
  const share = (way: Vector3): number => off.dot(way) / Math.max(reach(all, way), 1e-6);
  const out = sides.reduce((best, way) => (share(way) > share(best) ? way : best));
  const tip = at.addScaledVector(out, reach(box, out) + long * 0.08);
  return [tip.clone().addScaledVector(out, long), tip];
}

/** The arrow along ``line`` as a shape ``thick`` across, its head at the end of it. */
export function arrowShape(line: readonly Vector3[], thick: number): BufferGeometry {
  const tip = line.at(-1) ?? new Vector3();
  const long = thick * 4.4;
  const path = new CatmullRomCurve3([...line], false, "centripetal");
  const total = path.getLength();
  // The line stops inside the head, which points the way the line ends.
  const neck = Math.max(0, 1 - (long * 0.8) / total);
  const base = path.getPointAt(neck);
  const way = tip.clone().sub(base).normalize();
  const kept = Array.from({ length: 25 }, (_, i) => path.getPointAt((neck * i) / 24));
  const shaft = new TubeGeometry(
    new CatmullRomCurve3(kept, false, "centripetal"),
    48,
    thick / 2,
    12,
  );
  const head = new ConeGeometry(thick * 1.6, long, 28);
  head.translate(0, -long / 2, 0);
  head.applyMatrix4(
    new Matrix4().compose(
      tip,
      new Quaternion().setFromUnitVectors(new Vector3(0, 1, 0), way),
      new Vector3(1, 1, 1),
    ),
  );
  const made = mergeGeometries([shaft, head]);
  shaft.dispose();
  head.dispose();
  return made;
}
