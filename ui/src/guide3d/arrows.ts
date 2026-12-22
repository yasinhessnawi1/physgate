/** The arrows drawn over a picture of the build: which way to tip it, or how a wheel turns. */
import {
  type BufferGeometry,
  CatmullRomCurve3,
  ConeGeometry,
  Matrix4,
  Quaternion,
  TubeGeometry,
  Vector3,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

import type { Arrow } from "../api/buildGuide";

const RAD = Math.PI / 180;

/** Places along the arrow from its tail to its tip. */
export function arrowLine(arrow: Arrow): readonly Vector3[] {
  if (arrow.kind === "straight") return [new Vector3(...arrow.start), new Vector3(...arrow.end)];
  const first = { x: 1, y: 2, z: 0 }[arrow.axis];
  const n = Math.max(8, Math.ceil(Math.abs(arrow.sweep) / 6));
  return Array.from({ length: n + 1 }, (_, i) => {
    const angle = (arrow.start + (arrow.sweep * i) / n) * RAD;
    const at: [number, number, number] = [...arrow.centre];
    at[first] = (at[first] ?? 0) + arrow.radius * Math.cos(angle);
    const second = (first + 1) % 3;
    at[second] = (at[second] ?? 0) + arrow.radius * Math.sin(angle);
    return new Vector3(...at);
  });
}

/** The arrow as a shape ``thick`` across its line, its head at the end of it. */
export function arrowShape(arrow: Arrow, thick: number): BufferGeometry {
  const line = arrowLine(arrow);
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
