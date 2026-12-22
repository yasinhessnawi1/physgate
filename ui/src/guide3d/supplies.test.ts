// @vitest-environment happy-dom
/** Every tool and supply has a drawing of its own, and an arrow points where the guide says. */
import { Box3, Vector3 } from "three";
import { describe, expect, it } from "vitest";

import { type Arrow, SUPPLIES } from "../api/buildGuide";
import { arrowLine, arrowShape } from "./arrows";
import { framed } from "./shop";
import { drawSupply } from "./supplies";

describe("the tools and supplies", () => {
  it.each(SUPPLIES)("%s", (name) => {
    const box = new Box3();
    let triangles = 0;
    const finishes = new Set<string>();
    for (const { geometry, finish } of drawSupply(name)) {
      geometry.computeBoundingBox();
      if (geometry.boundingBox !== null) box.union(geometry.boundingBox);
      const at = geometry.getAttribute("position");
      triangles += at.count / 3;
      finishes.add(finish);
      expect(Array.from(at.array).every(Number.isFinite)).toBe(true);
    }
    const size = box.getSize(new Vector3());
    expect(Math.min(size.x, size.y, size.z)).toBeGreaterThan(2);
    expect(Math.max(size.x, size.y, size.z)).toBeLessThan(400);
    expect(triangles).toBeGreaterThan(200);
    expect(triangles).toBeLessThan(60_000);
  });

  it("no two are the same drawing", () => {
    const seen = SUPPLIES.map((name) =>
      drawSupply(name)
        .map(
          ({ geometry, finish }) => `${finish} ${String(geometry.getAttribute("position").count)}`,
        )
        .join(),
    );
    expect(new Set(seen).size).toBe(SUPPLIES.length);
  });
});

describe("an arrow over the build", () => {
  const round = (axis: "x" | "y" | "z", start: number, sweep: number): Arrow => ({
    kind: "round",
    centre: [1, 2, 3],
    axis,
    radius: 10,
    start,
    sweep,
  });
  const ends = (arrow: Arrow) => {
    const line = arrowLine(arrow);
    return [line[0], line.at(-1)].map((p) => p?.toArray().map((v) => Math.round(v * 10) / 10));
  };

  it("turns y to z about x, z to x about y and x to y about z", () => {
    expect(ends(round("x", 0, 90))).toEqual([[1, 12, 3], [1, 2, 13]]); // prettier-ignore
    expect(ends(round("y", 0, 90))).toEqual([[1, 2, 13], [11, 2, 3]]); // prettier-ignore
    expect(ends(round("z", 0, 90))).toEqual([[11, 2, 3], [1, 12, 3]]); // prettier-ignore
    expect(ends(round("z", 0, -90))[1]).toEqual([1, -8, 3]);
  });

  it("has its head at the end of its line", () => {
    const shape = arrowShape({ kind: "straight", start: [0, 0, 0], end: [100, 0, 0] }, 4);
    const at = shape.getAttribute("position");
    let [tail, head] = [0, 0];
    for (let i = 0; i < at.count; i++) {
      const wide = Math.hypot(at.getY(i), at.getZ(i));
      if (at.getX(i) < 50) tail = Math.max(tail, wide);
      else head = Math.max(head, wide);
      expect(at.getX(i)).toBeLessThanOrEqual(100.001);
    }
    expect(head).toBeGreaterThan(2 * tail);
  });
});

describe("a small picture's camera", () => {
  it("holds every point, and one of them is near its edge", () => {
    const points = [new Vector3(-90, 4, 0), new Vector3(70, -8, 20), new Vector3(0, 30, -15)];
    const from = new Vector3(0.75, -0.95, 0.8);
    const { target, far } = framed(points, from, 24, 4 / 3);
    const out = from.clone().normalize();
    const side = new Vector3(0, 0, 1).cross(out).normalize();
    const up = out.clone().cross(side);
    const half = Math.tan((12 * Math.PI) / 180);
    const edges = points.map((point) => {
      const p = point.clone().sub(target);
      const away = far - p.dot(out);
      return Math.max(Math.abs(p.dot(side)) / (away * half * (4 / 3)), Math.abs(p.dot(up)) / (away * half)); // prettier-ignore
    });
    expect(Math.max(...edges)).toBeLessThanOrEqual(0.881);
    expect(Math.max(...edges)).toBeGreaterThan(0.87);
  });
});
