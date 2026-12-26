// @vitest-environment happy-dom
/**
 * The stage's own behaviour, on real scenes with a renderer that draws nothing: turning by itself
 * and by hand, standing still where nothing may move, bringing a step in again, and giving back
 * every shape and look it made.
 */
import { BufferGeometry, Material, type PerspectiveCamera, type Scene } from "three";
import type * as Three from "three";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type Guide, guideAnswer } from "../api/buildGuide";
import served from "../api/served/build-guide.json";
import type { StageOptions } from "./engine";
import { openShop } from "./shop";

const drawn = vi.hoisted(() => ({
  frames: [] as { eye: [number, number, number]; places: Map<string, string> }[],
  lost: 0,
  freed: 0,
}));

vi.mock("three", async (original) => {
  const three = await original<typeof Three>();
  class WebGLRenderer {
    domElement = document.createElement("canvas");
    shadowMap = { enabled: false, type: 0 };
    toneMapping = 0;
    toneMappingExposure = 1;
    setPixelRatio() {
      return undefined;
    }
    setSize() {
      return undefined;
    }
    render(scene: Scene, camera: PerspectiveCamera) {
      const places = new Map<string, string>();
      scene.children.forEach((one, i) => {
        if (one instanceof three.Group)
          places.set(String(i), `${one.visible ? "" : "hidden "}${one.position.toArray().map((v) => v.toFixed(2)).join()}`); // prettier-ignore
      });
      drawn.frames.push({ eye: camera.position.toArray(), places });
    }
    dispose() {
      drawn.freed += 1;
    }
    forceContextLoss() {
      drawn.lost += 1;
    }
  }
  class PMREMGenerator {
    fromScene() {
      return { texture: new three.Texture() };
    }
    dispose() {
      return undefined;
    }
  }
  return { ...three, WebGLRenderer, PMREMGenerator };
});

/** The made-up guide with no file to read, so every shape in it is drawn here. */
const answer = guideAnswer(served);
if (answer.state !== "shown") throw new Error("the kept answer shows a guide");
const guide: Guide = {
  ...answer.guide,
  models: new Map(),
  parts: new Map(
    [...answer.guide.parts].map(([id, part]) => [
      id,
      {
        ...part,
        drawn: part.drawn ?? {
          name: "plain_block",
          sizes: { width: 40, length: 40, height: 3 },
          datasheet: null,
          resistance: null,
        },
      },
    ]),
  ),
};

const later = guide.assembly.at(-1)?.arrivals.at(-1)?.instances.at(-1) ?? "";

let now = 0;
let waiting: FrameRequestCallback[] = [];

/** Let ``seconds`` pass, a frame each 50 ms, for as long as the stage asks for frames. */
function pass(seconds: number): void {
  const until = now + seconds * 1000;
  while (now < until) {
    now += 50;
    const due = waiting;
    waiting = [];
    for (const one of due) one(now);
    vi.advanceTimersByTime(50);
  }
}
const last = () => {
  const found = drawn.frames.at(-1);
  if (found === undefined) throw new Error("nothing is drawn");
  return found;
};
const bearing = () => {
  const [x, y] = last().eye;
  return Math.atan2(y, x);
};

beforeEach(() => {
  drawn.frames.length = 0;
  drawn.lost = drawn.freed = 0;
  now = 0;
  waiting = [];
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(performance, "now").mockImplementation(() => now);
  vi.stubGlobal("requestAnimationFrame", (one: FrameRequestCallback) => waiting.push(one));
  vi.stubGlobal("cancelAnimationFrame", () => {
    waiting = [];
  });
  vi.stubGlobal("ResizeObserver", undefined);
  vi.stubGlobal("IntersectionObserver", undefined);
  // This document draws nothing; the engine only asks whether it could.
  // eslint-disable-next-line @typescript-eslint/unbound-method -- called on the canvas below
  const real = HTMLCanvasElement.prototype.getContext;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (
    this: HTMLCanvasElement,
    ...asked: unknown[]
  ) {
    return asked[0] === "webgl2" ? ({} as never) : real.apply(this, asked as never);
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function opened(options: Partial<StageOptions> = {}, of = guide) {
  const shop = await openShop(of, "/api/runs/0/run-7");
  const host = document.createElement("div");
  Object.defineProperties(host, { clientWidth: { value: 800 }, clientHeight: { value: 500 } });
  const stage = shop.open(host, { theme: "light", still: false, ...options });
  return { shop, host, stage };
}

describe("turning by itself", () => {
  it("turns for as long as it is asked to", async () => {
    const { stage } = await opened();
    stage.show({ kind: "whole", apart: 0, turning: true });
    pass(2);
    const before = bearing();
    pass(1);
    expect(bearing() - before).toBeCloseTo(0.32, 1);
    stage.show({ kind: "whole", apart: 0, turning: false });
    pass(0.2);
    const stopped = bearing();
    pass(1);
    expect(bearing()).toBe(stopped);
    expect(waiting).toHaveLength(0);
  });

  it.each([
    ["an arrow key's turn", (s: { turn(a: number, u: number): void }) => { s.turn(8, 0); }], // prettier-ignore
    ["a zoom", (s: { zoom(r: number): void }) => { s.zoom(1.2); }], // prettier-ignore
  ] as const)("%s stops it, says so, and it turns again when asked", async (_, act) => {
    const taken = vi.fn();
    const { stage } = await opened({ taken });
    stage.show({ kind: "whole", apart: 0, turning: true });
    pass(2);
    act(stage);
    expect(taken).toHaveBeenCalledTimes(1);
    pass(0.2);
    const held = bearing();
    pass(1);
    expect(bearing()).toBe(held);
    act(stage);
    expect(taken).toHaveBeenCalledTimes(1);
    // What the page shows then, and what its button asks for next.
    stage.show({ kind: "whole", apart: 0, turning: false });
    stage.show({ kind: "whole", apart: 0, turning: true });
    pass(0.2);
    const again = bearing();
    pass(1);
    expect(bearing() - again).toBeCloseTo(0.32, 1);
  });

  it("a drag stops it too", async () => {
    const taken = vi.fn();
    const { stage, host } = await opened({ taken });
    stage.show({ kind: "whole", apart: 0, turning: true });
    pass(2);
    const canvas = host.querySelector("canvas");
    if (canvas === null) throw new Error("no canvas");
    canvas.setPointerCapture = () => undefined;
    const point = (kind: string, x: number) =>
      canvas.dispatchEvent(
        new PointerEvent(kind, { pointerId: 1, clientX: x, clientY: 50, pointerType: "mouse" }),
      );
    point("pointerdown", 100);
    expect(taken).not.toHaveBeenCalled();
    point("pointermove", 98);
    expect(taken).not.toHaveBeenCalled();
    point("pointermove", 60);
    expect(taken).toHaveBeenCalledTimes(1);
  });

  it("a finger that scrolls the page past it leaves it turning, and one that goes across stops it", async () => {
    const taken = vi.fn();
    const { stage, host } = await opened({ taken });
    stage.show({ kind: "whole", apart: 0, turning: true });
    pass(2);
    const canvas = host.querySelector("canvas");
    if (canvas === null) throw new Error("no canvas");
    canvas.setPointerCapture = () => undefined;
    const finger = (kind: string, x: number, y: number) =>
      canvas.dispatchEvent(
        new PointerEvent(kind, { pointerId: 1, clientX: x, clientY: y, pointerType: "touch" }),
      );
    finger("pointerdown", 100, 50);
    for (let i = 1; i <= 10; i++) finger("pointermove", 100 + i, 50 + 12 * i);
    finger("pointerup", 110, 170);
    expect(taken).not.toHaveBeenCalled();
    const before = bearing();
    pass(1);
    expect(bearing() - before).toBeCloseTo(0.32, 1);
    finger("pointerdown", 100, 50);
    finger("pointermove", 120, 54);
    expect(taken).toHaveBeenCalledTimes(1);
  });
});

const sensor = 2;
const places = () => [...last().places.values()].join(" ");
/** Every part's place once the step is finished. */
async function finished(): Promise<string> {
  const { stage } = await opened({ still: true });
  stage.show({ kind: "step", index: sensor });
  pass(0.05);
  return places();
}

describe("a step", () => {
  it("brings its parts in over and over, and leaves the view where a person turned it", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(1.2);
    stage.turn(90, 0);
    pass(0.1);
    const turned = last().eye;
    drawn.frames.length = 0;
    pass(20);
    const in_ = drawn.frames.map((one) => [...one.places.values()].join(" ") === settled);
    const begun = in_.filter((one, i) => !one && in_[i - 1] === true).length;
    expect(begun).toBeGreaterThanOrEqual(2);
    expect(last().eye).toEqual(turned);
  });

  it("stops at the frame it is at, and goes on from there", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(1);
    stage.play(false);
    pass(0.1);
    const held = places();
    expect(held).not.toBe(settled);
    pass(10);
    expect(places()).toBe(held);
    expect(waiting).toHaveLength(0);
    stage.turn(30, 0);
    pass(0.1);
    expect(places()).toBe(held);
    stage.play(true);
    pass(0.1);
    expect(places()).not.toBe(held);
    // The next step plays by itself, also after a stop.
    stage.play(false);
    stage.show({ kind: "step", index: sensor });
    pass(1);
    expect(waiting).toHaveLength(1);
  });

  it("stops at the first frame of its next time round as at any other", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(3.5);
    expect(places()).toBe(settled);
    for (let i = 0; i < 60 && places() === settled; i++) pass(0.05);
    const first = places();
    expect(first).not.toBe(settled);
    stage.play(false);
    pass(1);
    expect(places()).toBe(first);
    stage.play(true);
    pass(1);
    expect(places()).not.toBe(first);
    expect(places()).not.toBe(settled);
  });

  it("stands finished until it is played, then plays from its beginning", async () => {
    const settled = await finished();
    const { stage } = await opened({ still: true });
    stage.show({ kind: "step", index: sensor });
    stage.play(false);
    pass(0.1);
    expect(places()).toBe(settled);
    stage.play(true);
    pass(0.3);
    expect(places()).not.toBe(settled);
  });

  it("stands finished at once where nothing may move by itself", async () => {
    const moving = await opened();
    moving.stage.show({ kind: "step", index: sensor });
    pass(3.5);
    moving.stage.play(false);
    pass(0.1);
    const settled = places();
    const eye = last().eye;
    const { stage } = await opened({ still: true });
    drawn.frames.length = 0;
    stage.show({ kind: "step", index: sensor });
    pass(0.05);
    expect(drawn.frames).toHaveLength(1);
    expect([...last().places.values()].join(" ")).toBe(settled);
    last().eye.forEach((v, i) => {
      expect(v).toBeCloseTo(eye[i] ?? NaN, 3);
    });
    expect(waiting).toHaveLength(0);
  });
});

describe("the rest between two times round", () => {
  /** A step that has just finished, and waits to begin again. */
  async function resting() {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(3.3);
    expect(places()).toBe(settled);
    drawn.frames.length = 0;
    return { stage, settled };
  }
  it("draws nothing, and then the step begins again", async () => {
    const { settled } = await resting();
    pass(1.4);
    expect(drawn.frames).toHaveLength(0);
    expect(waiting).toHaveLength(0);
    pass(1);
    expect(drawn.frames.length).toBeGreaterThan(5);
    expect(places()).not.toBe(settled);
  });

  it("is no longer for a view that is turned in it", async () => {
    const { stage, settled } = await resting();
    pass(1);
    stage.turn(30, 0);
    pass(0.4);
    expect(drawn.frames).toHaveLength(1);
    expect(places()).toBe(settled);
    expect(vi.getTimerCount()).toBe(1);
    pass(1);
    expect(drawn.frames.length).toBeGreaterThan(5);
  });

  it("goes on through a change of the theme", async () => {
    const { stage, settled } = await resting();
    pass(1);
    stage.set({ theme: "dark", still: false });
    stage.play(true);
    pass(0.4);
    expect(places()).toBe(settled);
    expect(vi.getTimerCount()).toBe(1);
    pass(1);
    expect(places()).not.toBe(settled);
  });

  it("ends when the step is stopped, which then begins again when played", async () => {
    const { stage, settled } = await resting();
    stage.play(false);
    expect(vi.getTimerCount()).toBe(0);
    pass(10);
    expect(places()).toBe(settled);
    expect(drawn.frames).toHaveLength(1);
    stage.play(true);
    pass(1);
    expect(places()).not.toBe(settled);
  });

  it.each([
    ["another step", { kind: "step", index: 1 }],
    ["the whole build", { kind: "whole", apart: 0, turning: false }],
  ] as const)("ends when %s is shown", async (_, what) => {
    const { stage } = await resting();
    expect(vi.getTimerCount()).toBe(1);
    stage.show(what);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("ends with the stage", async () => {
    const { stage } = await resting();
    expect(vi.getTimerCount()).toBe(1);
    stage.destroy();
    expect(vi.getTimerCount()).toBe(0);
    pass(5);
    expect(drawn.frames).toHaveLength(0);
  });
});

describe("a view that is off the screen", () => {
  let sees: (on: boolean) => void;
  beforeEach(() => {
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(said: (entries: { isIntersecting: boolean }[]) => void) {
          sees = (on) => {
            said([{ isIntersecting: on }]);
          };
        }
        observe() {
          return undefined;
        }
        disconnect() {
          return undefined;
        }
      },
    );
  });

  it("draws nothing, and goes on from where it was once it is seen", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(1);
    sees(false);
    pass(0.1);
    const held = places();
    expect(held).not.toBe(settled);
    drawn.frames.length = 0;
    pass(20);
    expect(drawn.frames).toHaveLength(0);
    expect(waiting).toHaveLength(0);
    sees(true);
    pass(0.1);
    expect(places()).not.toBe(held);
    expect(places()).not.toBe(settled);
    pass(1.5);
    expect(places()).toBe(settled);
  });

  it("ends its rest, and rests and begins again once it is seen", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(3.3);
    expect(vi.getTimerCount()).toBe(1);
    sees(false);
    expect(vi.getTimerCount()).toBe(0);
    // An arrow key turns a view that is out of sight; that starts no rest.
    stage.turn(5, 0);
    pass(0.1);
    expect(vi.getTimerCount()).toBe(0);
    drawn.frames.length = 0;
    pass(20);
    expect(drawn.frames).toHaveLength(0);
    sees(true);
    pass(1);
    expect(places()).toBe(settled);
    pass(2);
    expect(places()).not.toBe(settled);
  });
});

describe("a change of the page's theme or of the wish for less motion", () => {
  const ground = (stage: unknown) =>
    ((stage as { scene: Scene }).scene.background as { getHex(): number }).getHex();

  it("keeps a stopped step at its frame, stopped, and the view where it was turned", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(1);
    stage.turn(30, 0);
    stage.play(false);
    pass(0.1);
    const [held, eye, light] = [places(), last().eye, ground(stage)];
    expect(held).not.toBe(settled);
    stage.set({ theme: "dark", still: false });
    pass(5);
    expect(ground(stage)).not.toBe(light);
    expect(places()).toBe(held);
    expect(last().eye).toEqual(eye);
    expect(waiting).toHaveLength(0);
    stage.play(true);
    pass(0.1);
    expect(places()).not.toBe(held);
    expect(places()).not.toBe(settled);
  });

  it("stands a playing step finished once less motion is wanted", async () => {
    const settled = await finished();
    const { stage } = await opened();
    stage.show({ kind: "step", index: sensor });
    pass(0.7);
    stage.set({ theme: "light", still: true });
    pass(0.05);
    expect(places()).toBe(settled);
    const eye = last().eye;
    pass(10);
    expect(last().eye).toEqual(eye);
    expect(places()).toBe(settled);
    expect([waiting.length, vi.getTimerCount()]).toEqual([0, 0]);
  });
});

describe("giving back what was made", () => {
  it("the shop and its stage leave no shape and no look behind", async () => {
    const live = new Set<object>();
    // eslint-disable-next-line @typescript-eslint/unbound-method -- called on each shape below
    const free = BufferGeometry.prototype.dispose;
    vi.spyOn(BufferGeometry.prototype, "dispose").mockImplementation(function (
      this: BufferGeometry,
    ) {
      live.delete(this);
      free.call(this);
    });
    // eslint-disable-next-line @typescript-eslint/unbound-method -- called on each look below
    const freeLook = Material.prototype.dispose;
    const looks = new Set<object>();
    vi.spyOn(Material.prototype, "dispose").mockImplementation(function (this: Material) {
      looks.add(this);
      freeLook.call(this);
    });
    const { shop, stage, host } = await opened();
    stage.show({ kind: "whole", apart: 0, turning: false });
    // Every shape the stage has in its scene, found through a frame of its own.
    const scene = (stage as unknown as { scene: Scene }).scene;
    const used = new Set<Material>();
    scene.traverse((node) => {
      const { geometry: shape, material } = node as {
        geometry?: BufferGeometry;
        material?: Material;
      };
      if (shape !== undefined) live.add(shape);
      if (material !== undefined) used.add(material);
    });
    expect(live.size).toBeGreaterThan(5);
    expect(used.size).toBeGreaterThan(5);
    stage.destroy();
    shop.destroy();
    expect(live.size).toBe(0);
    expect([...used].filter((one) => !looks.has(one))).toEqual([]);
    expect([drawn.freed, drawn.lost]).toEqual([1, 1]);
    expect(host.childElementCount).toBe(0);
  });

  it("the small pictures give back theirs", async () => {
    const { shop } = await opened();
    const canvas = document.createElement("canvas");
    const surface = { fillRect: () => undefined, drawImage: () => undefined };
    Object.defineProperty(canvas, "getContext", { value: () => surface });
    const freed = vi.spyOn(BufferGeometry.prototype, "dispose");
    shop.picture(canvas, { kind: "supply", supply: "multimeter" }, "light");
    shop.picture(canvas, { kind: "part", part: "screw" }, "light");
    const shown = guide.tests[0]?.steps[0]?.shows.find((one) => one.kind === "build");
    if (shown === undefined) throw new Error("the kept guide has a picture with arrows");
    const before = freed.mock.calls.length;
    shop.picture(canvas, shown, "dark");
    expect(freed.mock.calls.length).toBeGreaterThan(before);
    expect(drawn.frames).toHaveLength(4);
    shop.destroy();
    expect(drawn.lost).toBe(1);
  });
});

describe("a part that no step brings", () => {
  it("is in the finished build and in no picture of a step", async () => {
    // The first part goes in later than the last step, the way a battery does.
    const steps = guide.assembly.map((step) => ({
      ...step,
      arrivals: step.arrivals
        .map((move) => ({ ...move, instances: move.instances.filter((id) => id !== later) }))
        .filter((move) => move.instances.length > 0),
    }));
    const { stage } = await opened({}, { ...guide, assembly: steps });
    const shown = () => [...last().places.values()].map((one) => !one.startsWith("hidden"));
    const nth = guide.instances.findIndex((one) => one.id === later);
    guide.assembly.forEach((_, index) => {
      stage.show({ kind: "step", index });
      pass(0.2);
      expect(shown()[nth], `step ${String(index)}`).toBe(false);
    });
    stage.show({ kind: "whole", apart: 0, turning: false });
    pass(0.2);
    expect(shown()[nth]).toBe(true);
  });
});
