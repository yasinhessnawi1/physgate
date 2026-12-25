// @vitest-environment happy-dom
/** Every tool and supply has a drawing of its own, and an arrow points where its meaning says. */
import { Box3, Vector3 } from "three";
import { describe, expect, it, vi } from "vitest";

import { type Arrow, FORWARDS, type Front, SUPPLIES } from "../api/buildGuide";
import { arrowLine, arrowShape } from "./arrows";
import { FINISHES } from "./materials";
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
          ({ geometry, finish }) =>
            `${finish} ${String(Array.from(geometry.getAttribute("position").array).reduce((sum, v) => sum + Math.abs(v), 0))}`,
        )
        .join(),
    );
    expect(new Set(seen).size).toBe(SUPPLIES.length);
  });
});

describe("the fuses", () => {
  it("are ceramic: white tubes with metal caps, and no wire to be seen inside", () => {
    const pieces = drawSupply("fuses");
    expect(pieces.map((one) => one.finish).sort()).toEqual(["darkSteel", "nylonPale", "tin"]);
    for (const { finish } of pieces) expect(FINISHES[finish]).not.toHaveProperty("clear");
    // The dark rings lie at the caps, so nothing dark crosses the tube between them.
    const dark = pieces
      .find((one) => one.finish === "darkSteel")
      ?.geometry.getAttribute("position");
    const xs = Array.from({ length: dark?.count ?? 0 }, (_, i) => Math.abs(dark?.getX(i) ?? 0));
    expect(Math.min(...xs)).toBeGreaterThan(9);
  });
});

describe("a multimeter's screen", () => {
  /** The words printed on a drawing, and whether its screen carries the sign of a sound. */
  const screen = (name: "multimeter" | "multimeter_beep" | "multimeter_volts") => {
    const words: string[] = [];
    const surface = { font: "10px x", fillText: (word: string) => words.push(word) };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(surface as never);
    const pieces = drawSupply(name);
    vi.restoreAllMocks();
    return { words, sound: pieces.some((one) => one.finish === "ink" && one.print === null) };
  };

  it("shows nothing when it is off, a sound for a beep, and volts without a value", () => {
    expect(screen("multimeter")).toEqual({ words: [], sound: false });
    expect(screen("multimeter_beep")).toEqual({ words: [], sound: true });
    const volts = screen("multimeter_volts");
    expect(volts.sound).toBe(false);
    expect(volts.words.join()).toMatch(/V$/);
    expect(volts.words.join()).not.toMatch(/[0-9]/);
  });
});

describe("an arrow over the build", () => {
  // A build 100 long, 60 wide and 80 tall about z = 0, its wheels beside it, its nose in front,
  // for each way it may go: ``put`` turns what is ahead, to the left and up into its frame.
  const AHEAD = {
    "+x": [1, 0],
    "-x": [-1, 0],
    "+y": [0, 1],
    "-y": [0, -1],
  } as const;
  const world = (forward: Front["forward"]) => {
    const [ax, ay] = AHEAD[forward];
    const put = (ahead: number, left: number, up: number) =>
      new Vector3(ahead * ax - left * ay, ahead * ay + left * ax, up);
    const box = (at: [number, number, number], half: [number, number, number]) =>
      new Box3().setFromPoints([
        put(at[0] - half[0], at[1] - half[1], at[2] - half[2]),
        put(at[0] + half[0], at[1] + half[1], at[2] + half[2]),
      ]);
    const boxes = new Map([
      ["body", box([0, 0, 0], [50, 30, 40])],
      ["nose", box([48, 0, -10], [4, 10, 5])],
      ["tail", box([-48, 0, 10], [4, 10, 5])],
      ["left_wheel", box([0, 34, -20], [20, 3, 20])],
      ["right_wheel", box([0, -34, -20], [20, 3, 20])],
    ]);
    const line = (arrow: Arrow) => {
      const points = arrowLine(arrow, { forward, at: "nose" }, boxes);
      // Back into ahead, left and up, whichever way the build goes.
      return points.map((p) => ({ ahead: p.x * ax + p.y * ay, left: p.y * ax - p.x * ay, up: p.z })); // prettier-ignore
    };
    const ends = (arrow: Arrow) => {
      const all = line(arrow);
      const [tail, top, tip] = [all[0], all[Math.floor(all.length / 2)], all.at(-1)];
      if (tail === undefined || top === undefined || tip === undefined) throw new Error("no line");
      return { tail, top, tip };
    };
    return { ends };
  };

  describe.each(FORWARDS)("on a build that goes along %s", (forward) => {
    const { ends } = world(forward);

    it("points ahead to drive forward, and behind to drive back", () => {
      const on = ends({ kind: "drive_forward" });
      expect(on.tail.ahead).toBeGreaterThan(50);
      expect(on.tip.ahead).toBeGreaterThan(on.tail.ahead + 20);
      const back = ends({ kind: "drive_back" });
      expect(back.tail.ahead).toBeLessThan(-50);
      expect(back.tip.ahead).toBeLessThan(back.tail.ahead - 20);
    });

    it("falls forward over the top to tilt", () => {
      const { tail, tip } = ends({ kind: "tilt_forward" });
      expect(tip.ahead).toBeGreaterThan(tail.ahead + 20);
      expect(tip.up).toBeLessThan(tail.up);
      expect(tail.up).toBeGreaterThan(40);
    });

    it("goes from the front round to the side it turns to", () => {
      const left = ends({ kind: "turn_left" });
      expect(left.tail.left).toBeLessThan(-20);
      expect(left.top.ahead).toBeGreaterThan(20);
      expect(left.tip.left).toBeGreaterThan(20);
      const right = ends({ kind: "turn_right" });
      expect(right.tail.left).toBeGreaterThan(20);
      expect(right.top.ahead).toBeGreaterThan(20);
      expect(right.tip.left).toBeLessThan(-20);
    });

    it.each(["left", "right"] as const)("goes forward over the %s wheel, outside it", (side) => {
      const { tail, top, tip } = ends({ kind: "wheel_forward", wheel: `${side}_wheel`, side });
      expect(tail.ahead).toBeLessThan(-15);
      expect(tip.ahead).toBeGreaterThan(15);
      expect(top.up).toBeGreaterThan(0);
      expect(top.left * (side === "left" ? 1 : -1)).toBeGreaterThan(37);
    });

    it("comes from outside to the part it points at", () => {
      const nose = ends({ kind: "points_at", at: "nose" });
      expect(nose.tail.ahead).toBeGreaterThan(nose.tip.ahead + 20);
      expect(nose.tip.ahead).toBeGreaterThan(52);
      expect(ends({ kind: "points_at", at: "tail" }).tip.ahead).toBeLessThan(-52);
    });
  });

  it("points at a part of a build with no front, and says no way to go", () => {
    const boxes = new Map([["body", new Box3(new Vector3(-9, -9, 0), new Vector3(9, 9, 9))]]);
    expect(arrowLine({ kind: "points_at", at: "body" }, null, boxes)).toHaveLength(2);
    expect(arrowLine({ kind: "drive_forward" }, null, boxes)).toHaveLength(0);
  });

  it("has its head at the end of its line", () => {
    const shape = arrowShape([new Vector3(), new Vector3(100, 0, 0)], 4);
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
