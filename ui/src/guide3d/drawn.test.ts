// @vitest-environment happy-dom
/** Every part the app can draw is a real shape, of the sizes it is given and not too heavy. */
import { Box3, Vector3 } from "three";
import { describe, expect, it } from "vitest";

import { DRAWINGS, DRAWN_SIZES, type Drawing } from "../api/buildGuide";
import { draw, rings } from "./drawn";
import { threaded } from "./kit";

type Sizes = Readonly<Record<string, number>>;

/** Sizes unlike any real part's, so a size that was built in would show. */
const SIZES: Readonly<Partial<Record<Drawing, Sizes>>> = {
  capacitor: { length: 21, radius: 5 },
  cartridge_fuse: { length: 26, radius: 4 },
  foam_pad: { width: 12, depth: 20, tall_outside: 18, tall_inside: 23 },
  foam_tape: { width: 9, length: 30, height: 2 },
  fuse_clip: { width: 9, length: 7, height: 11 },
  fuse_holder: { length: 52, radius: 6 },
  header_socket: { length: 25.4, height: 7 },
  hex_standoff: { across_flats: 6, bore: 3, length: 14 },
  lipo_2s_xt60: { width: 40, length: 120, height: 22 },
  lock_nut: { across_flats: 7, height: 5 },
  miter_gear_20: { bore: 5, hub_length: 6, hub_radius: 8, length: 15, outer_radius: 16 },
  nut: { across_flats: 7, height: 3.2 },
  o_ring: { ring_radius: 20, section_radius: 2 },
  pigtail_fuse: { length: 17, radius: 3 },
  pin_strip: { length: 25.4 },
  plain_block: { width: 11, length: 12, height: 13 },
  plain_cylinder: { radius: 6, height: 17 },
  push_on_ring: { bore: 4, height: 0.5, outer: 11 },
  round_cell: { length: 44, radius: 5.2 },
  screw_button: { length: 9 },
  screw_set: { length: 7 },
  screw_socket: { length: 23 },
  screw_socket_m2: { length: 13 },
  shaft_collar: { bore: 5, height: 6, outer: 12 },
  shaft_with_flat: { across_flat: 5, length: 31, radius: 3 },
  strap: { width: 25, span: 70, thick: 2, drop: 30 },
  washer: { outer: 9, inner: 4.3, height: 0.8 },
};
/** Where each ends along x, y and z: the server holds a part's space to these same ends. */
type Ends = readonly (readonly [number | null, number | null])[];
const no = [null, null] as const;
const about = (size: number) => [-size / 2, size / 2] as const;
const ENDS: Readonly<Partial<Record<Drawing, Ends>>> = {
  capacitor: [about(10), about(10), [null, 21]],
  cartridge_fuse: [about(8), about(26), about(8)],
  foam_pad: [about(12), about(20), [-23, 0]],
  foam_tape: [about(9), about(30), [0, 2]],
  fuse_clip: [about(9), about(7), [0, 11]],
  fuse_holder: [about(12), about(52), no],
  header_socket: [no, about(25.4), [null, 7]],
  hex_standoff: [no, about(6), [0, 14]],
  lipo_2s_xt60: [about(40), about(120), [-11, 31]],
  lock_nut: [no, about(7), about(5)],
  miter_gear_20: [about(32), about(32), [0, 15]],
  nut: [no, about(7), about(3.2)],
  o_ring: [about(44), about(44), about(4)],
  pigtail_fuse: [about(6), about(17), about(6)],
  pin_strip: [no, about(25.4), no],
  plain_block: [about(11), about(12), [0, 13]],
  plain_cylinder: [about(12), about(12), [0, 17]],
  push_on_ring: [about(11), about(11), about(0.5)],
  round_cell: [about(10.4), about(10.4), [0, 44]],
  screw_button: [no, no, [-9, null]],
  screw_set: [no, no, [-7, null]],
  screw_socket: [no, no, [-23, null]],
  screw_socket_m2: [no, no, [-13, null]],
  shaft_collar: [about(12), about(12), about(6)],
  shaft_with_flat: [about(6), [-3, 2], [0, 31]],
  strap: [about(70), about(25), [-28, 2]],
  washer: [about(9), about(9), about(0.8)],
};

/** The loose wires of a part, which its space leaves out. */
const LOOSE = /^(wire|nylonPale)/;

function measured(name: Drawing, sizes: Sizes = SIZES[name] ?? {}, loose = true) {
  const box = new Box3();
  let triangles = 0;
  for (const { geometry, finish } of draw(name, sizes, name === "resistor" ? 10_000 : null)) {
    if (!loose && LOOSE.test(finish)) continue;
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

  it.each(Object.entries(DRAWN_SIZES) as [Drawing, readonly string[]][])(
    "%s ends where its sizes say",
    (name, wanted) => {
      expect(Object.keys(SIZES[name] ?? {}).sort()).toEqual([...wanted]);
      const { box } = measured(name, SIZES[name], false);
      const ends = ENDS[name] ?? [];
      expect(ends).toHaveLength(3);
      (["x", "y", "z"] as const).forEach((axis, i) => {
        const [low, high] = ends[i] ?? no;
        if (low !== null) expect(Math.abs(box.min[axis] - low), `${axis} low`).toBeLessThan(0.8);
        if (high !== null) expect(Math.abs(box.max[axis] - high), `${axis} high`).toBeLessThan(0.8);
      });
    },
  );

  it.each(Object.entries(DRAWN_SIZES) as [Drawing, readonly string[]][])(
    "%s takes no size from the app",
    (name, wanted) => {
      for (const gone of wanted) {
        const rest = Object.fromEntries(
          Object.entries(SIZES[name] ?? {}).filter(([one]) => one !== gone),
        );
        expect(() => draw(name, rest), gone).toThrow(gone);
      }
    },
  );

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

  // Each as its maker's own drawing or sheet has it, over all, in millimetres.
  it.each([
    ["balboa_board", 69.1, 109.2, 8],
    // From one shaft's end to the other; its board is the tallest of it without the wheels.
    ["balboa_kit", 107, 109.2, null],
    ["camera_module_3", 25, 23.9, 11.3],
    ["lever_switch", 20, 17.1, 6.4],
    ["micro_gearmotor", 12, 10, 40.6],
    ["ph_header_3", 7.9, null, null],
    ["xt60_plug", 15.5, null, 8.1],
  ] as const)("%s has its maker's sizes", (name, x, y, z) => {
    const { size } = measured(name);
    for (const [side, said] of [
      [size.x, x],
      [size.y, y],
      [size.z, z],
    ] as const)
      if (said !== null) expect(Math.abs(side - said)).toBeLessThan(0.8);
  });

  it("a shaft without a flat is round, and one with a flat is not", () => {
    const wide = (across_flat: number) =>
      measured("shaft_with_flat", { across_flat, length: 20, radius: 2 }).size.y;
    expect(wide(4)).toBeCloseTo(4, 1);
    expect(wide(3)).toBeCloseTo(3, 1);
  });

  it("a resistor's rings say its own value", () => {
    const names = (ohm: number) => rings(ohm).join(" ");
    expect(names(10_000)).toBe("ringBrown plastic plastic wireRed ringBrown");
    expect(names(20_000)).toBe("wireRed plastic plastic wireRed ringBrown");
    expect(names(4.75)).toBe("wireYellow wirePurple wireGreen tin ringBrown");
    expect(() => draw("resistor", {})).toThrow("for a value");
  });

  it("a thread has its real pitch, and a bounded number of turns however long it is", () => {
    expect(threaded(1.5, 16).length).toBeGreaterThan(60);
    expect(threaded(1.5, 16).length).toBeLessThan(70);
    expect(threaded(1.5, 1e6).length).toBeLessThan(500);
  });
});
