// @vitest-environment happy-dom
/** Every part the app can draw is a real shape, of a sane size and not too heavy to turn. */
import { Box3, Vector3 } from "three";
import { describe, expect, it } from "vitest";

import { DRAWINGS } from "../api/buildGuide";
import { draw } from "./drawn";

function measured(name: (typeof DRAWINGS)[number], sizes: Record<string, number> = {}) {
  const box = new Box3();
  let triangles = 0;
  for (const { geometry } of draw(name, sizes)) {
    geometry.computeBoundingBox();
    if (geometry.boundingBox !== null) box.union(geometry.boundingBox);
    triangles += geometry.getAttribute("position").count / 3;
  }
  return { box, size: box.getSize(new Vector3()), triangles };
}

describe("the drawn parts", () => {
  it.each(DRAWINGS)("%s", (name) => {
    const { size, triangles } = measured(name);
    for (const side of [size.x, size.y, size.z]) {
      expect(side).toBeGreaterThan(0.2);
      expect(side).toBeLessThan(150);
    }
    expect(triangles).toBeGreaterThan(8);
    expect(triangles).toBeLessThan(40_000);
  });

  it("the gearmotor has its datasheet's lengths: 66.5 mm of body and 12.5 mm of shaft", () => {
    const { box, size } = measured("gearmotor_25d");
    expect(box.max.z).toBeCloseTo(12.5, 1);
    expect(box.min.z).toBeCloseTo(-66.5, 1);
    expect(size.y).toBeCloseTo(25, 0);
  });

  it("the distance sensor is 44.5 mm across its ears and 13.5 mm deep to its windows", () => {
    const { box, size } = measured("sharp_ir_sensor");
    expect(size.y).toBeCloseTo(44.5, 1);
    expect(box.max.x).toBeGreaterThan(13.4);
    expect(box.max.x).toBeLessThan(14.5);
    expect(box.min.z).toBeCloseTo(-12.4, 0);
  });

  it("a screw is as long as it is asked to be", () => {
    expect(measured("screw_socket", { length: 16 }).box.min.z).toBeCloseTo(-16, 5);
    expect(measured("screw_button", { length: 6 }).box.min.z).toBeCloseTo(-6, 5);
  });
});
