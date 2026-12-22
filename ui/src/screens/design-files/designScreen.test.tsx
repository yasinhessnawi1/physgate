// @vitest-environment happy-dom
/**
 * The Design files screen with a build guide, over the answer the server's own route gives for a
 * small made-up guide (``api/served/build-guide.json``; a server test holds it to the route). The
 * 3D engine is a stand-in, since a test's document draws no WebGL: it records what it is asked to
 * show, which is what the screen decides.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DRAWINGS, guideAnswer } from "../../api/buildGuide";
import served from "../../api/served/build-guide.json";
import listing from "../../api/served/design-files-listing.json";
import type { EngineLoader, Show } from "../../guide3d/engine";
import DesignScreen from "./DesignScreen";
import { partsOf } from "./guide/Assemble";
import { sectionOf, stepIndex } from "./guide/words";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-7";
const RUNS = {
  runs: [
    { root: 0, name: "run-7", run_id: "r-7", manifest_id: "m", gate_mode: "on", os_layer: null },
  ],
};
const CONFIG = {
  manifest_id: "m",
  config: {
    run_id: "r-7",
    gate_mode: "on",
    harness: { commit: "fedcba9876543210" },
    auth: "api_key",
    brief_sha256: "a",
    seed: 7,
    models: { roles: { mechanical: "model-x" }, decomposition: "model-x" },
    os_layer: null,
  },
};
const STATUS = {
  next_step: { kind: "session", subtask_id: "s1" },
  halted: null,
  owed_halt: null,
  completion: { owner: false, modules: [] },
};

let answers: Record<string, readonly [number, unknown]> = {};
let shown: Show[] = [];
let calls: string[] = [];
const engine: EngineLoader = () =>
  Promise.resolve(() =>
    Promise.resolve({
      open: () => ({
        show: (what) => {
          shown.push(what);
        },
        replay: () => {
          calls.push("replay");
        },
        turn: (across, up) => {
          calls.push(`turn ${String(across)} ${String(up)}`);
        },
        zoom: () => {
          calls.push("zoom");
        },
        reset: () => {
          calls.push("reset");
        },
        destroy: () => {
          calls.push("destroy");
        },
      }),
      picture: () => undefined,
      destroy: () => undefined,
    }),
  );
const noEngine: EngineLoader = () => Promise.reject(new Error("it offers no WebGL"));

let root: Root | null = null;
let box: HTMLElement;

beforeEach(() => {
  shown = [];
  calls = [];
  window.localStorage.clear();
  window.location.hash = "";
  answers = {
    "/api/runs": [200, RUNS],
    [`${BASE}/config`]: [200, CONFIG],
    [`${BASE}/status`]: [200, STATUS],
    [`${BASE}/design-files`]: [200, { ...listing, modules: [] }],
    [`${BASE}/build-guide`]: [200, served],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) => {
      const [status, body] = answers[input] ?? [404, { error: "no such route" }];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

async function open(query = "", load: EngineLoader = engine) {
  if (root === null) {
    box = document.createElement("div");
    document.body.append(box);
    root = createRoot(box);
  }
  const mounted = root;
  await act(async () => {
    mounted.render(
      <DesignScreen
        setHeader={() => undefined}
        query={new URLSearchParams(`run=0/run-7${query}`)}
        engine={load}
      />,
    );
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}

const text = () => box.textContent;
const button = (name: string) =>
  [...box.querySelectorAll("button")].find((b) => b.textContent.includes(name) || b.title === name);
const press = (target: EventTarget, key: string) => {
  act(() => {
    target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  });
};

describe("which tab opens", () => {
  it("opens the guide first where the run has one", async () => {
    await open();
    expect(box.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toBe(
      "Build guide",
    );
    expect(text()).toContain("Build a small stand");
    expect(shown.at(-1)).toMatchObject({ kind: "whole", apart: 0 });
  });

  it("opens the files for an address that names a module, as links from other screens do", async () => {
    await open("&module=bracket");
    expect(box.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toBe("All files");
    expect(text()).toContain("No design files in this run");
  });

  it("is the files alone, under one line that says so, where the run has no guide", async () => {
    answers[`${BASE}/build-guide`] = [200, { state: "none" }];
    await open();
    expect(text()).toContain("This run has no build guide.");
    expect(box.querySelector('[role="tablist"]')).toBeNull();
    expect(text()).toContain("No design files in this run");
  });

  it("says why a guide that failed a rule is not shown, and shows nothing of it", async () => {
    answers[`${BASE}/build-guide`] = [200, { state: "refused", reasons: ["plug floats"] }];
    await open();
    expect(text()).toContain("The build guide is not shown");
    expect(text()).toContain("plug floats");
    expect(text()).not.toContain("Build a small stand");
    expect(shown).toEqual([]);
  });

  it("refuses an answer that is not the layout this page reads", async () => {
    const changed = structuredClone(served) as unknown as { guide: { schema: number } };
    changed.guide.schema = 2;
    answers[`${BASE}/build-guide`] = [200, changed];
    await open();
    expect(text()).toContain("The build guide could not be read");
  });
});

describe("the assembly", () => {
  it("opens the step its address names, with its parts, its warning and its check", async () => {
    await open("&section=assemble&step=2");
    expect(shown.at(-1)).toEqual({ kind: "step", index: 1 });
    expect(text()).toContain("Step 2 of 3");
    expect(text()).toContain("2 × Screw M3 × 10");
    expect(text()).toContain("Do not use a longer screw.");
    expect(text()).toContain("Nothing wobbles.");
    expect(box.querySelector('[aria-current="step"]')?.textContent).toBe("2");
  });

  it("changes the step with the arrow keys, each step at its own address", async () => {
    await open("&section=assemble&step=2");
    press(window, "ArrowRight");
    expect(window.location.hash).toContain("section=assemble&step=3");
    press(window, "ArrowLeft");
    expect(window.location.hash).toContain("section=assemble&step=1");
  });

  it("turns the model, and not the page, with the arrow keys on the 3D view", async () => {
    await open("&section=assemble&step=2");
    const view = box.querySelector('[role="application"]');
    if (view === null) throw new Error("the 3D view is not there");
    press(view, "ArrowRight");
    expect(calls).toContain("turn 15 0");
    expect(window.location.hash).toBe("");
  });

  it("shows a step again and its other side", async () => {
    await open("&section=assemble&step=2");
    act(() => {
      button("Show again")?.click();
      button("See the other side")?.click();
    });
    expect(calls).toEqual(expect.arrayContaining(["replay", "turn 180 0"]));
  });

  it("says whose shape each bought part has", async () => {
    await open("&section=assemble&step=3");
    expect(text()).toContain("Drawn from the datasheet");
    const added = structuredClone(served) as unknown as {
      models: Record<string, { sha256: string }>;
    };
    added.models.sensor = { sha256: "a".repeat(64) };
    answers[`${BASE}/build-guide`] = [200, added];
    act(() => {
      root?.unmount();
    });
    root = null;
    await open("&section=assemble&step=3");
    expect(text()).toContain("Maker's 3D model");
  });

  it("keeps every word where no 3D can be drawn", async () => {
    await open("&section=assemble&step=1", noEngine);
    expect(text()).toContain("The 3D view is not shown: it offers no WebGL.");
    expect(text()).toContain("Plate on the table");
  });
});

describe("the ticks", () => {
  it("are remembered for this guide", async () => {
    await open("&section=get");
    expect(text()).toContain("2 things left to get");
    act(() => {
      box.querySelector<HTMLInputElement>('input[type="checkbox"]')?.click();
    });
    expect(text()).toContain("1 thing left to get");
    act(() => {
      root?.unmount();
    });
    root = null;
    await open("&section=get");
    expect(text()).toContain("1 thing left to get");
  });
});

describe("the other sections", () => {
  it.each([
    ["print", "Lies flat."],
    ["wire", "Plus and minus must never touch."],
    ["program", "Copy the program"],
    ["test", "Wave at the sensor."],
    ["fix", "Plug it in."],
  ])("%s", async (section, words) => {
    await open(`&section=${section}`);
    expect(text()).toContain(words);
  });

  it("names every wire by its two pins and its colour, for a reader who cannot see it", async () => {
    await open("&section=wire");
    expect(text()).toContain("Plus, red wire to VCC");
  });

  it("links a shop as an address of its own page, without telling it where from", async () => {
    await open("&section=get");
    const link = box.querySelector<HTMLAnchorElement>('a[href="https://shop.example/sensor"]');
    expect(link?.rel).toBe("noreferrer");
  });
});

describe("the address", () => {
  it("falls back to the overview and to a step the guide has", () => {
    expect(sectionOf("nowhere")).toBe("overview");
    expect(sectionOf("wire")).toBe("wire");
    expect([stepIndex(null, 3), stepIndex("0", 3), stepIndex("99", 3), stepIndex("x", 3)]).toEqual([
      0, 0, 2, 0,
    ]);
  });
});

describe("the reader", () => {
  const copy = () => structuredClone(served) as unknown as { guide: Record<string, never[]> };

  it("counts a step's parts by kind", () => {
    const answer = guideAnswer(served);
    if (answer.state !== "shown") throw new Error("the guide is not shown");
    const step = answer.guide.assembly[1];
    if (step === undefined) throw new Error("the guide has no second step");
    expect(partsOf(answer.guide, step)).toEqual([
      ["washer", 2],
      ["screw", 2],
      ["nut", 2],
    ]);
  });

  it("refuses a bare number, an unknown picture and a step of a part the guide lacks", () => {
    const bare = copy() as unknown as { guide: { cables: { width: unknown }[] } };
    if (bare.guide.cables[0] !== undefined) bare.guide.cables[0].width = 1.2;
    expect(() => guideAnswer(bare)).toThrow(/width/);
    const other = copy() as unknown as { guide: { parts: { drawn: { name: string } | null }[] } };
    const drawn = other.guide.parts[1]?.drawn;
    if (drawn != null) drawn.name = "teapot";
    expect(() => guideAnswer(other)).toThrow(/picture the app can draw/);
    const lost = copy() as unknown as { guide: { instances: unknown[] } };
    lost.guide.instances.pop();
    expect(() => guideAnswer(lost)).toThrow(/parts the guide has/);
  });

  it("knows a picture once", () => {
    expect(new Set(DRAWINGS).size).toBe(DRAWINGS.length);
  });
});
