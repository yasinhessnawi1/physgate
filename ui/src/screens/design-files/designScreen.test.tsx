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

import { type Arrow, DRAWINGS, guideAnswer, type Shown } from "../../api/buildGuide";
import served from "../../api/served/build-guide.json";
import served2 from "../../api/served/build-guide-new.json";
import unfinished from "../../api/served/build-guide-unfinished.json";
import listing from "../../api/served/design-files-listing.json";
import type { EngineLoader, Show } from "../../guide3d/engine";
import DesignScreen from "./DesignScreen";
import { partsOf, staysInView } from "./guide/Assemble";
import { ticksOf } from "./guide/Sections";
import { buildSays, sectionOf, stepIndex } from "./guide/words";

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
let pictures: Shown[] = [];
let taken: (() => void) | undefined;
let refusesNext = false;
/** What each stage was opened with, and what it was told changed since. */
let opened: object[] = [];
let told: object[] = [];
const engine: EngineLoader = () =>
  Promise.resolve(() =>
    Promise.resolve({
      open: (_, options) => {
        if (refusesNext) {
          refusesNext = false;
          throw new Error("the first try failed");
        }
        taken = options.taken;
        opened.push({ theme: options.theme, still: options.still });
        return {
          set: (now) => {
            told.push(now);
          },
          show: (what) => {
            shown.push(what);
          },
          play: (on) => {
            calls.push(on ? "play" : "stop");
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
        };
      },
      picture: (_, what) => {
        pictures.push(what);
      },
      destroy: () => undefined,
    }),
  );
const noEngine: EngineLoader = () => Promise.reject(new Error("it offers no WebGL"));

let root: Root | null = null;
let box: HTMLElement;

beforeEach(() => {
  shown = [];
  calls = [];
  pictures = [];
  opened = [];
  told = [];
  refusesNext = false;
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
    answers[`${BASE}/build-guide`] = [200, { state: "none", progress: null }];
    await open();
    expect(text()).toContain("No guide yet.");
    expect(text()).toContain("One is written by itself after an ordinary run has ended complete");
    expect(text()).toContain("one real guide took 4 calls and 2.98 USD");
    expect(text()).toContain("the README says how, under “Make a build guide by hand”");
    expect(box.querySelector('[role="tablist"]')).toBeNull();
    expect(text()).toContain("No design files in this run");
  });

  it("says why a guide that failed a rule is not shown, and shows nothing of it", async () => {
    answers[`${BASE}/build-guide`] = [
      200,
      { state: "refused", reasons: ["plug floats"], progress: null },
    ];
    await open();
    expect(text()).toContain("The build guide is not shown");
    expect(text()).toContain("plug floats");
    expect(text()).not.toContain("Build a small stand");
    expect(shown).toEqual([]);
  });

  it("refuses an answer that is not the layout this page reads", async () => {
    const changed = structuredClone(served) as unknown as { guide: { schema: number } };
    changed.guide.schema = 3;
    answers[`${BASE}/build-guide`] = [200, changed];
    await open();
    expect(text()).toContain("The build guide could not be read");
  });
});

describe("how the writing stands", () => {
  const progress = (more: object) => ({
    schema_version: 1,
    kind: "guide_progress",
    state: "writing",
    stage: null,
    started: "2026-12-23T10:00:00Z",
    limit: { value: 3600, unit: "s" },
    commit: null,
    failed: [],
    kept: false,
    resets: null,
    ...more,
  });
  const standing = () => box.querySelector(".pg-guide-standing")?.textContent ?? "";

  it("says what is done now while a first guide is written, and shows it once it is there", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      answers[`${BASE}/build-guide`] = [
        200,
        { state: "none", progress: progress({ stage: "assembly" }) },
      ];
      await open();
      expect(standing()).toContain("The build guide is being written");
      expect(standing()).toContain("Now: the assembly steps.");
      expect(standing()).toContain("Started 2026-12-23 10:00:00 UTC. It has at most 60 minutes.");
      answers[`${BASE}/build-guide`] = [
        200,
        { ...served, progress: progress({ state: "ready", commit: "0".repeat(40) }) },
      ];
      await act(async () => {
        vi.advanceTimersByTime(20_000);
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      await open();
      expect(standing()).toBe("");
      expect(text()).toContain("Build a small stand");
    } finally {
      vi.useRealTimers();
    }
  });

  it("names the section that failed, why, and how to try again, over what did pass", async () => {
    answers[`${BASE}/build-guide`] = [
      200,
      {
        ...served,
        progress: progress({
          state: "failed",
          failed: [{ section: "assembly", why: ["step 2 brings nut, which is brought already"] }],
        }),
      },
    ];
    await open("&section=get");
    expect(standing()).toContain("The build guide is not whole");
    expect(standing()).toContain("Assembly steps");
    expect(standing()).toContain("step 2 brings nut, which is brought already");
    expect(standing()).toContain("It is not tried again by itself.");
    expect(standing()).toContain("the README says how, under “Make a build guide by hand”");
    expect(standing()).toContain("What did pass the checks is shown below.");
    expect(box.querySelectorAll(".pg-guide-item").length).toBeGreaterThan(0);
  });

  it("says that the guide below is the one from before, where the attempt is not in it", async () => {
    answers[`${BASE}/build-guide`] = [
      200,
      {
        ...served,
        progress: progress({
          state: "failed",
          kept: true,
          failed: [{ section: "guide", why: ["The writer was stopped."] }],
        }),
      },
    ];
    await open("&section=get");
    expect(standing()).toContain("The new build guide was not put in place");
    expect(standing()).toContain("The guide below is the one from before.");
    expect(standing()).not.toContain("What did pass the checks is shown below.");
  });

  it.each([
    ["failed", "alert"],
    ["waiting", "status"],
    ["writing", "status"],
  ])("tells a screen reader that the guide is %s", async (state, role) => {
    answers[`${BASE}/build-guide`] = [200, { state: "none", progress: progress({ state }) }];
    await open();
    expect(box.querySelector(".pg-guide-standing")?.getAttribute("role")).toBe(role);
  });

  it("says that none was made where nothing of a guide is there", async () => {
    const failed = progress({
      state: "failed",
      failed: [{ section: "guide", why: ["The writer could not be started."] }],
    });
    answers[`${BASE}/build-guide`] = [200, { state: "none", progress: failed }];
    await open();
    expect(standing()).toContain("No build guide was made");
    expect(standing()).not.toContain("The build guide is not whole");
    expect(standing()).toContain("The writer could not be started.");
  });

  it("does not say that none was made where one is there and is not shown", async () => {
    const failed = progress({
      state: "failed",
      failed: [{ section: "guide", why: ["The writer was stopped."] }],
    });
    answers[`${BASE}/build-guide`] = [
      200,
      { state: "refused", reasons: ["step 2 has no part"], progress: failed },
    ];
    await open();
    expect(standing()).toContain("The build guide is not whole");
    expect(standing()).not.toContain("No build guide was made");
  });

  it("says when a guide that waits for the usage limit can go on", async () => {
    answers[`${BASE}/build-guide`] = [
      200,
      { state: "none", progress: progress({ state: "waiting", resets: "18:00 UTC" }) },
    ];
    await open();
    expect(standing()).toContain("It can go on after: 18:00 UTC.");
  });
});

describe("a picture of the build", () => {
  const seenAt = (elevation: number) => {
    const changed = structuredClone(served) as unknown as {
      guide: { tests: { steps: { shows: { kind: string; elevation?: unknown }[] }[] }[] };
    };
    const shows = changed.guide.tests[0]?.steps[0]?.shows ?? [];
    const build = shows.find((one) => one.kind === "build");
    if (build === undefined) throw new Error("the kept guide has a picture of the build");
    build.elevation = { value: elevation, unit: "deg" };
    return () => guideAnswer(changed);
  };

  it.each([-20, 0, 90, 160])("is not read when it is taken from %d degrees up", (elevation) => {
    expect(seenAt(elevation)).toThrow("above the ground and not straight down");
  });

  it.each([0.5, 40, 89.5])("is read when it is taken from %d degrees up", (elevation) => {
    expect(seenAt(elevation)).not.toThrow();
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

  it("plays each step until it is stopped there, and shows its other side", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined })); // prettier-ignore
    await open("&section=assemble&step=2");
    expect(calls.at(-1)).toBe("play");
    act(() => {
      button("Stop")?.click();
    });
    expect(calls.at(-1)).toBe("stop");
    expect(button("Stop")).toBeUndefined();
    act(() => {
      button("Play")?.click();
    });
    expect(calls.at(-1)).toBe("play");
    act(() => {
      button("Stop")?.click();
      button("See the other side")?.click();
    });
    expect(calls.at(-1)).toBe("turn 180 0");
  });

  it("waits to be asked to play where the person wants less motion", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => undefined, removeEventListener: () => undefined })); // prettier-ignore
    await open("&section=assemble&step=2");
    expect(calls.at(-1)).toBe("stop");
    expect(button("Play")).toBeDefined();
  });

  it.each([
    ["plays each step again when it is opened again after a stop", false, "Stop", "Play", "play"],
    ["waits again in a step that was played and is opened again", true, "Play", "Stop", "stop"],
  ])("%s", async (_, still, before, after, does) => {
    vi.stubGlobal("matchMedia", () => ({ matches: still, addEventListener: () => undefined, removeEventListener: () => undefined })); // prettier-ignore
    await open("&section=assemble&step=2");
    act(() => {
      button(before)?.click();
    });
    expect(button(after)).toBeDefined();
    await open("&section=assemble&step=3");
    expect(button(before)).toBeDefined();
    await open("&section=assemble&step=2");
    expect(button(before)).toBeDefined();
    expect(button(after)).toBeUndefined();
    expect(calls.at(-1)).toBe(does);
  });

  it("stays the same view, stopped where it was, when the theme changes", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined })); // prettier-ignore
    await open("&section=assemble&step=2");
    act(() => {
      button("Stop")?.click();
    });
    const asked = shown.length;
    await act(async () => {
      document.documentElement.dataset.theme = "dark";
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    delete document.documentElement.dataset.theme;
    expect(opened).toEqual([{ theme: "light", still: false }]);
    expect(told).toEqual([{ theme: "dark", still: false }]);
    expect(calls).not.toContain("destroy");
    expect(calls.at(-1)).toBe("stop");
    expect(shown).toHaveLength(asked);
    expect(button("Play")).toBeDefined();
  });

  it("follows the wish for less motion while it is shown, its button and its view alike", async () => {
    let still = false;
    const heard = new Set<() => void>();
    vi.stubGlobal("matchMedia", () => ({
      get matches() {
        return still;
      },
      addEventListener: (_: string, one: () => void) => heard.add(one),
      removeEventListener: (_: string, one: () => void) => heard.delete(one),
    }));
    const wish = (now: boolean) => {
      act(() => {
        still = now;
        for (const one of heard) one();
      });
    };
    await open("&section=assemble&step=2");
    expect(button("Stop")).toBeDefined();
    wish(true);
    expect(told.at(-1)).toEqual({ theme: "light", still: true });
    expect(button("Play")).toBeDefined();
    expect(calls.at(-1)).toBe("stop");
    wish(false);
    expect(told.at(-1)).toEqual({ theme: "light", still: false });
    expect(button("Stop")).toBeDefined();
    expect(calls.at(-1)).toBe("play");
    // One who stopped it finds it stopped still; one who played it now wants less.
    act(() => {
      button("Stop")?.click();
    });
    wish(true);
    wish(false);
    expect(button("Play")).toBeDefined();
    act(() => {
      button("Play")?.click();
    });
    wish(true);
    expect(button("Play")).toBeDefined();
    expect(calls.at(-1)).toBe("stop");
  });

  it("says whose shape each bought part has", async () => {
    await open("&section=assemble&step=3");
    // Its page is a shop's, which is no datasheet, and the guide names none.
    expect(text()).toContain("Drawn by the app");
    expect(text()).not.toContain("Drawn from the datasheet");
    const sheet = structuredClone(served) as unknown as {
      guide: { parts: { id: string; source: unknown; drawn: { datasheet: unknown } | null }[] };
    };
    const sensor = sheet.guide.parts.find((one) => one.id === "sensor");
    if (sensor?.drawn == null) throw new Error("the guide draws no sensor");
    expect(sensor.source).toMatchObject({ kind: "maker" });
    sensor.drawn.datasheet = sensor.source;
    answers[`${BASE}/build-guide`] = [200, sheet];
    act(() => {
      root?.unmount();
    });
    root = null;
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
    expect(text()).toContain("3 things left to get");
    act(() => {
      box.querySelector<HTMLInputElement>('input[type="checkbox"]')?.click();
    });
    expect(text()).toContain("2 things left to get");
    act(() => {
      root?.unmount();
    });
    root = null;
    await open("&section=get");
    expect(text()).toContain("2 things left to get");
  });

  it("stand on no card that says stop, not yet or ask, and count none of them", async () => {
    answers[`${BASE}/build-guide`] = [200, served2];
    const boxes = () => box.querySelectorAll('input[type="checkbox"]').length;
    await open("&section=assemble&step=3");
    expect(boxes()).toBe(1);
    await open("&section=assemble&step=4");
    expect(boxes()).toBe(0);
    await open("&section=wire");
    expect(text()).toContain("The battery, last of all");
    expect(text()).toContain("Stop here: a person who knows electronics looks first");
    // The battery's picture waits, and that of the fuse, which only its name calls one. So do the
    // last of the checks: every other one is ticked off.
    const joints = served2.guide.wiring.filter((one) => !one.stops);
    expect(joints.map((one) => one.id)).toEqual(["power"]);
    const open_ = [
      ...served2.guide.wiring_first.steps,
      ...served2.guide.wiring_checks.steps,
    ].filter((one) => !one.stops);
    // Three stops: the look at the parts, and the two at the end of the checks.
    expect(served2.guide.wiring_first.steps.at(-1)?.stops).toBe(true);
    expect(open_).toHaveLength(
      served2.guide.wiring_first.steps.length + served2.guide.wiring_checks.steps.length - 3,
    );
    // The look at the parts is read before the first picture of a joint.
    const early = "Stop here: a person who knows electronics looks at the parts";
    expect(text()).toContain(early);
    expect(text().indexOf(early)).toBeLessThan(
      text().indexOf(served2.guide.wiring[0]?.title ?? "no picture"),
    );
    expect(boxes()).toBe(joints.length + open_.length);
    const early_ = served2.guide.wiring_first.steps.length - 1;
    const guide = guideAnswer(structuredClone(served2));
    if (guide.state !== "shown") throw new Error("the guide is not shown");
    expect(ticksOf(guide.guide, "wire")).toEqual([
      ...open_.slice(0, early_).map((one) => `do.${one.id}`),
      "wire.power",
      ...open_.slice(early_).map((one) => `do.${one.id}`),
    ]);
    expect(ticksOf(guide.guide, "assemble")).toHaveLength(3);
  });
});

describe("a tip beside a step", () => {
  const TIP = "Push the hex key all the way into the screw before you turn it.";
  const withTip = (stops: boolean) => {
    const guide = structuredClone(served2);
    Object.assign(guide.guide.assembly[3] ?? {}, {
      tip: { id: "key_all_in", text: TIP, source: { kind: "written_after_the_run_by_code" } },
      stops,
    });
    Object.assign(guide.guide, { wording: "with_tips" });
    return guide;
  };
  const tips = () => [...box.querySelectorAll(".pg-guide-tip")].map((one) => one.textContent);

  it("is marked as a tip, is no warning, and shows no name of the program's own", async () => {
    answers[`${BASE}/build-guide`] = [200, withTip(false)];
    await open("&section=assemble&step=4");
    expect(tips()).toEqual([`Tip: ${TIP}`]);
    // All else of the step is as in a guide without tips.
    expect(text()).toContain(served2.guide.assembly[3]?.title);
    expect(box.querySelector(".pg-guide-know")).not.toBeNull();
    expect(box.querySelector(".pg-guide-warning .pg-guide-tip")).toBeNull();
    expect(box.querySelector(".pg-guide-tip [data-icon]")).toBeNull();
    expect(text()).not.toContain("key_all_in");
    // The step is worded by an AI, and its tip is not: the page says so of both.
    expect(box.querySelector(".pg-guide-sources")?.textContent).toContain(
      "Written after the run by this program",
    );
  });

  it("is read before the work of the step, and after its warnings and what comes first", async () => {
    const guide = withTip(false);
    Object.assign(guide.guide.assembly[3] ?? {}, {
      before: ["Look at the shaft."],
      warning: "Do not press on it.",
    });
    answers[`${BASE}/build-guide`] = [200, guide];
    await open("&section=assemble&step=4");
    const order = [...box.querySelectorAll(".pg-guide-step > *")].map((one) => one.className);
    const at = (name: string) => order.findIndex((one) => one.split(" ").includes(name));
    expect(at("pg-guide-warning")).toBeGreaterThan(-1);
    expect(at("pg-guide-before")).toBeGreaterThan(at("pg-guide-warning"));
    expect(at("pg-guide-tip")).toBeGreaterThan(at("pg-guide-before"));
    expect(at("pg-guide-do")).toBeGreaterThan(at("pg-guide-tip"));
  });

  it("is not shown in a step that stops", async () => {
    answers[`${BASE}/build-guide`] = [200, withTip(true)];
    await open("&section=assemble&step=4");
    expect(tips()).toEqual([]);
  });

  it("is none in a guide of an earlier wording, which opens as before", async () => {
    const older = structuredClone(served2);
    for (const step of older.guide.assembly) delete (step as { tip?: null }).tip;
    answers[`${BASE}/build-guide`] = [200, older];
    await open("&section=assemble&step=4");
    expect(text()).toContain(served2.guide.assembly[3]?.title);
    expect(tips()).toEqual([]);
  });
});

describe("the parts to lay out before the first joint", () => {
  const laid = (step: number) =>
    box.querySelectorAll(`.pg-guide-dos > li:nth-child(${String(step)}) .pg-guide-lines > li`);

  it("stand in a list, each on a line of its own", async () => {
    const [first] = served2.guide.wiring_first.steps;
    expect(first?.items.length).toBeGreaterThan(1);
    answers[`${BASE}/build-guide`] = [200, served2];
    await open("&section=wire");
    expect([...laid(1)].map((one) => one.textContent)).toEqual(first?.items);
    expect(laid(2)).toHaveLength(0);
  });

  it("are none in a guide of the older wording, which still opens", () => {
    const older = structuredClone(served2) as unknown as {
      guide: { wiring_first: { steps: { items?: unknown }[] } };
    };
    for (const step of older.guide.wiring_first.steps) delete step.items;
    const read = guideAnswer(older);
    if (read.state !== "shown") throw new Error("the guide is not shown");
    expect(read.guide.wiringFirst?.steps.map((one) => one.items.length)).toEqual(
      served2.guide.wiring_first.steps.map(() => 0),
    );
  });
});

describe("the other sections", () => {
  it.each([
    ["print", "Lies flat."],
    ["wire", "Plus and minus must never touch."],
    ["program", "Copy the program"],
    ["test", "Wave at the sensor."],
    ["fix", "Look for a loose wire."],
  ])("%s", async (section, words) => {
    await open(`&section=${section}`);
    expect(text()).toContain(words);
  });

  it("names every wire by its two pins and its colour, for a reader who cannot see it", async () => {
    await open("&section=wire");
    expect(text()).toContain("Plus, red wire to VCC");
    // And in sight, the shared lines too: only the words around the colour are for a listener.
    const seen = [...box.querySelectorAll(".pg-guide-colour")].map((one) => {
      const copy = one.cloneNode(true) as HTMLElement;
      copy.querySelectorAll(".pg-visually-hidden").forEach((hidden) => {
        hidden.remove();
      });
      return copy.textContent;
    });
    expect(seen).toEqual(["black wire", "red wire", "white wire"]);
  });

  it("links a shop as an address of its own page, without telling it where from", async () => {
    await open("&section=get");
    const link = box.querySelector<HTMLAnchorElement>('a[href="https://shop.example/sensor"]');
    expect(link?.rel).toBe("noreferrer");
    expect(link?.target).toBe("_blank");
    expect(link?.textContent.trim()).toBe("A shop");
  });

  describe("in the desktop app, which opens no outside address", () => {
    const mark = (value: unknown) => {
      Object.defineProperty(window, "__physgateApp", { value, configurable: true });
    };
    afterEach(() => {
      Reflect.deleteProperty(window, "__physgateApp");
    });
    const outside = () => [...box.querySelectorAll('a[href^="http"], a[target]')];
    const addresses = () =>
      [...box.querySelectorAll(".pg-guide-address")].map((one) => one.textContent);

    it("shows a shop's address as text, with its name", async () => {
      mark(true);
      await open("&section=get");
      expect(outside()).toEqual([]);
      expect(addresses()).toContain("https://shop.example/sensor");
      expect(text()).toContain("A shop https://shop.example/sensor");
    });

    it("shows a maker's address as text, in every section that names one", async () => {
      const named = new Set<string>();
      for (const section of ["get", "print", "assemble", "assemble&step=2", "assemble&step=3"]) {
        mark(false);
        await open(`&section=${section}`);
        const links = outside().map((one) => one.getAttribute("href"));
        act(() => root?.unmount());
        root = null;
        mark(true);
        await open(`&section=${section}`);
        expect(outside()).toEqual([]);
        expect(addresses()).toEqual(links);
        links.forEach((one) => named.add(one ?? ""));
        act(() => root?.unmount());
        root = null;
      }
      expect([...named].sort()).toEqual([
        "https://maker.example/part",
        "https://shop.example/sensor",
      ]);
    });

    it("still saves the guide's files by the server's own address", async () => {
      mark(true);
      await open("&section=program");
      const saves = [...box.querySelectorAll("a[download]")].map((a) => a.getAttribute("href"));
      expect(saves.length).toBeGreaterThan(0);
      for (const one of saves) expect(one).toMatch(/^\/api\/runs\/0\/run-7\/build-guide\/files\/[0-9a-f]{64}$/); // prettier-ignore
    });
  });
});

describe("the pictures", () => {
  it("shows every different thing a shopping row gives, and its tools", async () => {
    await open("&section=get");
    const rows = [...box.querySelectorAll(".pg-guide-item")];
    expect(rows.map((row) => row.querySelectorAll("canvas").length)).toEqual([3, 2, 2]);
    expect(pictures).toEqual([
      ...["screw", "washer", "nut", "sensor", "plug"].map((part) => ({ kind: "part", part })),
      ...["multimeter", "hex_keys"].map((supply) => ({ kind: "supply", supply })),
    ]);
  });

  // The second row gives two different things, and the third none.
  it.each([
    ["counted", 2, "The build takes 6."],
    ["not counted", null, null],
  ])("says how many of one thing the build takes where it was %s", async (_, second, said) => {
    const guide = structuredClone(served);
    // Three screws of three kinds that a reader sees as one.
    for (const part of guide.guide.parts)
      if (["screw", "washer", "nut"].includes(part.id)) part.name = "Screw M3";
    const { gives } = guide.guide.shopping[0] as unknown as { gives: { count: unknown }[] };
    Object.assign(gives[1] ?? {}, {
      count: second === null ? null : { value: second, unit: "piece" },
    });
    answers[`${BASE}/build-guide`] = [200, guide];
    await open("&section=get");
    expect(
      [...box.querySelectorAll(".pg-guide-item")].map(
        (row) => row.querySelector(".pg-guide-needed")?.textContent ?? null,
      ),
    ).toEqual([said, null, null]);
  });

  it("shows a part and a tool of one name as two pictures", async () => {
    const said = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const named = JSON.parse(
      JSON.stringify(served).replaceAll('"plug"', '"hex_keys"'),
    ) as typeof served;
    const row = named.guide.shopping[1] as { supplies: string[] };
    row.supplies = ["hex_keys"];
    answers[`${BASE}/build-guide`] = [200, named];
    await open("&section=get");
    const rows = [...box.querySelectorAll(".pg-guide-item")];
    expect(rows.map((one) => one.querySelectorAll("canvas").length)).toEqual([3, 3, 2]);
    expect(said.mock.calls.filter(([one]) => String(one).includes("same key"))).toEqual([]);
    said.mockRestore();
  });

  it("shows parts of one name once in a shopping row", async () => {
    const alike = structuredClone(served);
    const names = alike.guide.parts as { id: string; name: string }[];
    for (const one of names) if (one.id === "washer") one.name = "Screw or washer";
    for (const one of names) if (one.id === "screw") one.name = "Screw or washer";
    answers[`${BASE}/build-guide`] = [200, alike];
    await open("&section=get");
    const [first] = [...box.querySelectorAll(".pg-guide-item")];
    expect(first?.querySelectorAll("canvas").length).toBe(2);
  });

  it("puts a plain sign in every picture's place where no 3D can be drawn", async () => {
    await open("&section=get", noEngine);
    const rows = [...box.querySelectorAll(".pg-guide-item")];
    expect(rows.map((row) => row.querySelectorAll(".pg-guide-nopicture .pg-icon").length)).toEqual([
      3, 2, 2,
    ]);
  });

  it("shows what a test is about, and says what an arrow means", async () => {
    await open("&section=test");
    expect(pictures.map((one) => one.kind)).toEqual(["part", "build"]);
    expect(box.querySelector('[role="img"]')?.getAttribute("aria-label")).toBe(
      "The finished build, seen from its front right. An arrow over the top tips it forward, to the side with this part: Plug. An arrow points at this part: Sensor.",
    );
  });
});

describe("the view that turns by itself", () => {
  it("stops, and says so, when the person's system asks for less motion", async () => {
    let still = false;
    const heard = new Set<() => void>();
    vi.stubGlobal("matchMedia", () => ({
      get matches() {
        return still;
      },
      addEventListener: (_: string, one: () => void) => heard.add(one),
      removeEventListener: (_: string, one: () => void) => heard.delete(one),
    }));
    const wish = (now: boolean) => {
      act(() => {
        still = now;
        for (const one of heard) one();
      });
    };
    await open();
    expect(button("Stop turning")).toBeDefined();
    wish(true);
    expect(button("Turn by itself")).toBeDefined();
    expect(shown.at(-1)).toMatchObject({ turning: false });
    // Asked for, it turns all the same; and it does not begin by itself when the wish ends.
    act(() => button("Turn by itself")?.click());
    expect(shown.at(-1)).toMatchObject({ turning: true });
    wish(false);
    wish(true);
    wish(false);
    expect(button("Turn by itself")).toBeDefined();
    expect(shown.at(-1)).toMatchObject({ turning: false });
  });

  it("says it has stopped once a person takes it, and turns again when asked", async () => {
    await open();
    expect(button("Stop turning")).toBeDefined();
    act(() => taken?.());
    expect(button("Stop turning")).toBeUndefined();
    expect(shown.at(-1)).toMatchObject({ turning: false });
    act(() => button("Turn by itself")?.click());
    expect(button("Stop turning")).toBeDefined();
    expect(shown.at(-1)).toMatchObject({ turning: true });
  });

  it("no longer says it failed once a later try succeeds", async () => {
    refusesNext = true;
    await open();
    expect(text()).toContain("the first try failed");
    await act(async () => {
      document.documentElement.dataset.theme = "dark";
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    delete document.documentElement.dataset.theme;
    expect(text()).not.toContain("the first try failed");
    expect(button("Zoom in")).toBeDefined();
  });
});

describe("where things come from", () => {
  const written = "Written after the run by an AI";
  it.each([
    ["overview", "modules/stand/results/parts.tsv"],
    ["print", written],
    ["wire", written],
  ])("%s names the source of all it says", async (section, source) => {
    const only = structuredClone(served) as unknown as { guide: Record<string, unknown[]> };
    const run = { kind: "run", file: "modules/a.py" };
    const told = ["notes", "changes", "prints", "wiring"];
    for (const name of told)
      only.guide[name] = (only.guide[name] ?? []).map((one) => ({
        ...(one as object),
        source: run,
      }));
    answers[`${BASE}/build-guide`] = [200, only];
    await open(`&section=${section}`);
    // Only the facts, the print settings and the wiring's checks come from there here.
    expect(box.querySelector(".pg-guide-sources")?.textContent).toContain(source);
  });
});

describe("a place the run did not say outright", () => {
  it("is told with the part it is about, and where the step's entries come from", async () => {
    answers[`${BASE}/build-guide`] = [200, served2];
    await open("&section=assemble&step=2");
    const rows = [...box.querySelectorAll(".pg-guide-parts li")].map((one) => one.textContent);
    // How the drawing was made is nothing to act on, so it stands with the sources alone.
    expect(rows.filter((one) => one.includes("moved"))).toEqual([]);
    expect(box.querySelector(".pg-guide-sources")?.textContent).toContain(
      "Adjusted after the run: moved 0.4 mm along +z: modules/stand/assembly.py",
    );
    await open("&section=assemble&step=3");
    const row = [...box.querySelectorAll(".pg-guide-parts li")].find((one) =>
      one.textContent.includes("Sensor"),
    );
    expect(row?.textContent).toContain("The design does not record which way round it sits.");
    expect(row?.textContent).not.toContain("gives its size as");
    expect(box.querySelector(".pg-guide-sources")?.textContent).toContain(
      "Sensor: The design gives its size as 9 × 9 mm; this part is 10 × 10 mm.",
    );
  });

  it("refuses a part moved along no axis", () => {
    const wrong = structuredClone(served2) as unknown as {
      guide: { instances: { source: Record<string, unknown> }[] };
    };
    for (const { source } of wrong.guide.instances) if ("axis" in source) source.axis = "up";
    expect(() => guideAnswer(wrong)).toThrow(/axis/);
  });
});

describe("a part nobody drew", () => {
  it("has a plain shape that says so, with its size and without", async () => {
    const plain = structuredClone(served2) as unknown as {
      guide: { parts: { id: string; drawn: unknown }[] };
    };
    const sensor = plain.guide.parts.find((one) => one.id === "sensor");
    if (sensor === undefined) throw new Error("the guide has no sensor");
    const mm = (value: number) => ({ value, unit: "mm" });
    const sizes = { width: mm(16), length: mm(12), height: mm(6) };
    sensor.drawn = { name: "plain_block", sizes, datasheet: null, resistance: null };
    answers[`${BASE}/build-guide`] = [200, plain];
    await open("&section=get");
    const said = "No picture of this part";
    const sized = [...box.querySelectorAll(".pg-guide-plain")];
    expect(sized.length).toBeGreaterThan(0);
    for (const one of sized) {
      expect(one.querySelector("canvas")).not.toBeNull();
      expect(one.textContent).toBe(said);
    }
    const bare = [...box.querySelectorAll(".pg-guide-nopicture")];
    expect(bare.length).toBeGreaterThan(0);
    for (const one of bare) {
      expect(one.querySelector(".pg-icon")).not.toBeNull();
      expect(one.textContent).toBe(said);
    }
  });
});

describe("moving between sections", () => {
  it("opens the next one at its top, with the focus on its heading", async () => {
    const tops = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => undefined);
    await open("&section=get");
    expect(tops).not.toHaveBeenCalled();
    await open("&section=print");
    expect(tops).toHaveBeenCalledTimes(1);
    expect(document.activeElement?.tagName).toBe("H2");
    expect(document.activeElement?.textContent).toBe("Print");
    await open("&section=assemble&step=1");
    expect(tops).toHaveBeenCalledTimes(2);
    expect(document.activeElement?.textContent).toBe("Plate on the table");
    // A step is no section: the reader stays where they are.
    await open("&section=assemble&step=2");
    expect(tops).toHaveBeenCalledTimes(2);
    tops.mockRestore();
  });

  it("keeps the 3D view in sight only beside a longer text, and only when it fits whole", () => {
    expect(staysInView(600, 1200, 800)).toBe(true);
    expect(staysInView(600, 700, 800)).toBe(false);
    expect(staysInView(790, 1200, 800)).toBe(false);
  });
});

describe("the address", () => {
  it("falls back to the overview and to a step the guide has", () => {
    expect(sectionOf("nowhere")).toBe("overview");
    expect(sectionOf("wire")).toBe("wire");
    expect([stepIndex(null, 3), stepIndex("0", 3), stepIndex("99", 3), stepIndex("x", 3)]).toEqual([
      0, 0, 2, 0,
    ]);
    expect(stepIndex("2", 0)).toBe(0);
  });
});

describe("the reader", () => {
  const copy = () => structuredClone(served) as unknown as { guide: Record<string, never[]> };

  it("shows parts of one name in one row with their count", async () => {
    const guide = structuredClone(served2) as unknown as {
      guide: {
        parts: { id: string }[];
        instances: { id: string; part: string }[];
      };
    };
    const { parts, instances } = guide.guide;
    const screw = parts.find((one) => one.id === "screw");
    parts.push({ ...screw, id: "screw_b" });
    for (const one of instances) if (one.id === "screw_right") one.part = "screw_b";
    answers[`${BASE}/build-guide`] = [200, guide];
    await open("&section=assemble&step=2");
    const rows = [...box.querySelectorAll(".pg-guide-parts strong")].map((one) => one.textContent);
    expect(rows.filter((one) => one.includes("Screw"))).toEqual([
      expect.stringMatching(/^2 × Screw/),
    ]);
  });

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
    lost.guide.instances.shift();
    expect(() => guideAnswer(lost)).toThrow(/parts the guide has/);
  });

  it("refuses a size left out, one too many, a resistor of no value and an unknown tool", () => {
    type Loose = {
      guide: {
        parts: { drawn: { name: string; sizes: Record<string, unknown> } | null }[];
        shopping: { supplies: string[] }[];
      };
    };
    const changed = (edit: (held: Loose["guide"]) => void) => {
      const held = copy() as unknown as Loose;
      edit(held.guide);
      return () => guideAnswer(held);
    };
    const washer = (held: Loose["guide"]) =>
      held.parts.find((one) => one.drawn?.name === "washer")?.drawn;
    const size = { value: 3, unit: "mm" };
    expect(changed((held) => { delete washer(held)?.sizes.outer; })).toThrow(/sizes the picture washer/); // prettier-ignore
    expect(changed((held) => { Object.assign(washer(held)?.sizes ?? {}, { more: size }); })).toThrow(/sizes the picture washer/); // prettier-ignore
    expect(changed((held) => { Object.assign(washer(held)?.sizes ?? {}, { outer: { ...size, value: -1 } }); })).toThrow(/more than none/); // prettier-ignore
    expect(changed((held) => { Object.assign(washer(held) ?? {}, { name: "resistor", sizes: {} }); })).toThrow(/resistor/); // prettier-ignore
    expect(changed((held) => { held.shopping[2]?.supplies.push("teapot"); })).toThrow(/tool or a supply/); // prettier-ignore
  });

  it("refuses a part given twice in a line, and an arrow without what it needs", () => {
    type Loose = {
      guide: {
        front: unknown;
        shopping: { gives: unknown[] }[];
        tests: { steps: { shows: { arrows?: unknown[] }[] }[] }[];
      };
    };
    const changed = (edit: (held: Loose["guide"]) => void) => {
      const held = copy() as unknown as Loose;
      edit(held.guide);
      return () => guideAnswer(held);
    };
    const arrows = (one: unknown) => (held: Loose["guide"]) => {
      const shown = held.tests[0]?.steps[0]?.shows[1];
      if (shown !== undefined) shown.arrows = [one];
    };
    expect(changed((held) => { held.shopping[0]?.gives.push(held.shopping[0].gives[0]); })).toThrow(/once/); // prettier-ignore
    expect(changed((held) => { held.front = null; })).toThrow(/with a front/); // prettier-ignore
    expect(changed((held) => { held.front = { forward: "+z", at: "plug" }; })).toThrow(/forward/); // prettier-ignore
    expect(changed(arrows({ kind: "straight" }))).toThrow(/an arrow/);
    expect(changed(arrows({ kind: "points_at", at: "nose" }))).toThrow(/a part the guide has/);
    expect(changed(arrows({ kind: "drive_back" }))).not.toThrow();
  });

  it("says each arrow's way in words, from whichever side the build is seen", () => {
    const answer = guideAnswer(served);
    if (answer.state !== "shown") throw new Error("the guide is not shown");
    const { guide } = answer;
    const says = (azimuth: number, ...arrows: Arrow[]) =>
      buildSays(guide, { kind: "build", azimuth, elevation: 20, arrows });
    // It goes along +y, so its left is -x.
    expect(says(90, { kind: "turn_left" })).toBe("The finished build, seen from its front. An arrow over the top turns it to its left."); // prettier-ignore
    expect(says(180, { kind: "wheel_forward", wheel: "nut_left", side: "left" })).toBe("The finished build, seen from its left. An arrow over the left wheel rolls it forward."); // prettier-ignore
    expect(says(-90, { kind: "drive_back" })).toBe("The finished build, seen from its back. An arrow points back, away from this part: Plug."); // prettier-ignore
    expect(says(0, { kind: "turn_right" })).toMatch(/from its right\. .* to its right\.$/);
    expect(buildSays({ ...guide, front: null }, { kind: "build", azimuth: 0, elevation: 0, arrows: [] })).toBe("The finished build."); // prettier-ignore
  });

  it("knows a picture once", () => {
    expect(new Set(DRAWINGS).size).toBe(DRAWINGS.length);
  });
});

describe("a guide of the second version", () => {
  const show = async (guide: unknown, section: string) => {
    answers[`${BASE}/build-guide`] = [200, guide];
    await open(`&section=${section}`);
  };
  const warnings = () =>
    [...box.querySelectorAll(".pg-guide-safety li")].map((one) => one.textContent);

  it("says every safety warning in the place it is about, in the server's words", async () => {
    await show(served2, "assemble&step=4");
    const step = served2.guide.assembly[3];
    expect(step?.rule_warnings.length).toBeGreaterThan(0);
    expect(warnings()).toEqual(step?.rule_warnings.map((one) => `Safety. ${one.text}`));
    await show(served2, "wire");
    // What to measure first stands with the checks under the pictures.
    expect(warnings()).toEqual(
      [...served2.guide.wiring_rule_warnings, ...served2.guide.wiring_checks.rule_warnings].map(
        (one) => `Safety. ${one.text}`,
      ),
    );
    await show(served2, "get");
    expect(warnings()).toContainEqual(expect.stringContaining("is a lithium battery"));
    await show(served2, "program");
    expect(warnings()).toHaveLength(1);
    await show(served2, "print");
    expect(warnings()).toEqual([expect.stringContaining("Bracket is cut metal")]);
  });

  it("says before the first joint, and before all else, when nobody may solder", async () => {
    await show(served2, "wire");
    const [first] = box.querySelectorAll(".pg-guide-warning");
    expect(first?.textContent).toContain(
      "Solder only while nothing has power, and never on a battery itself.",
    );
    const joints = box.querySelector(".pg-guide-wirings");
    expect(
      first !== undefined && joints !== null
        ? first.compareDocumentPosition(joints) & Node.DOCUMENT_POSITION_FOLLOWING
        : 0,
    ).not.toBe(0);
  });

  it("lists what the design gives no position, with its step and without a picture", async () => {
    await show(served2, "assemble&step=4");
    expect(text()).toContain("1 × Bracket");
    expect(text()).toContain("Made from metal");
    expect(text()).toContain("1 × LiPo battery");
    expect(text()).toContain("Not in the picture: the design does not record its place.");
    expect(text()).toContain("No picture of this part");
    expect(text()).toContain("Arranged after the run");
    expect(pictures).not.toContainEqual({ kind: "part", part: "battery" });
  });

  it("numbers what is to be done, and puts what is only to be known beside it", async () => {
    await show(served2, "assemble&step=4");
    const lines = [...box.querySelectorAll(".pg-guide-do > li")].map((one) => one.textContent);
    // Two joints of one step may ask for the same thing in the same words.
    expect(lines).toEqual([
      "Stop here. Ask someone who knows the design how it is held, before you go on.",
      "Lay it on.",
      "Lay it on.",
    ]);
    // It drills, and the robot has a battery: that is out before anything is cut.
    const before = box.querySelector(".pg-guide-before");
    expect(before?.querySelector("h3")?.textContent).toBe("Before you start");
    expect(before?.querySelector("p")?.textContent).toMatch(
      /^First see that every battery and every cell is out of the robot/,
    );
    const first = box.querySelector(".pg-guide-do");
    expect(
      before !== null && first !== null
        ? before.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING
        : 0,
    ).not.toBe(0);
    expect(box.querySelector(".pg-guide-know")?.textContent).toBe("Its wires hold the capacitor.");
  });

  it("has the heading for what comes first only where there is something", async () => {
    const guide = structuredClone(served2) as unknown as { guide: { assembly: object[] } };
    Object.assign(guide.guide.assembly[3] ?? {}, { before: [] });
    await show(guide, "assemble&step=4");
    expect(box.querySelector(".pg-guide-before")).toBeNull();
  });

  it("says that the design has notes of its own, where they are, and what counts", async () => {
    await show(served2, "assemble&step=4");
    expect(box.querySelector(".pg-guide-more")?.textContent).toMatch(
      /^The design has notes of its own on this step, which this guide does not show\./,
    );
    expect(box.querySelector(".pg-guide-more")?.textContent).toMatch(
      /Where they differ from this guide, follow the guide\.$/,
    );
    expect(box.querySelector(".pg-guide-sources")?.textContent).toContain(
      "A note that is not shown here, lines 12 to 14 of modules/stand/assembly.py",
    );
    await show(served2, "assemble&step=1");
    expect(box.querySelector(".pg-guide-more")).toBeNull();
  });

  it("prints no words of a note, even where a file of a guide has some", async () => {
    const guide = structuredClone(served2) as unknown as { guide: { assembly: object[] } };
    const said = "Put the cells back in and press the shaft in.";
    Object.assign(guide.guide.assembly[3] ?? {}, {
      quotes: [{ text: said, source: { kind: "run", file: "a.md" } }],
    });
    await show(guide, "assemble&step=4");
    expect(text()).toContain("Bracket on the sensor");
    expect(text()).not.toContain(said);
    expect(box.querySelector("blockquote")).toBeNull();
  });

  it.each([true, false])(
    "offers a way on beside a step only where it does not stop (%s)",
    async (stops) => {
      const guide = structuredClone(served2) as unknown as { guide: { assembly: object[] } };
      Object.assign(guide.guide.assembly[3] ?? {}, { link: "wire", stops });
      await show(guide, "assemble&step=4");
      expect(text().includes("Open the wiring")).toBe(!stops);
    },
  );

  it("says that a section opened by its address has nothing in it", async () => {
    const guide = structuredClone(unfinished) as unknown as { guide: object };
    Object.assign(guide.guide, { prints: [], making: [], print_settings: [], print_note: null });
    await show(guide, "print");
    expect(text()).toContain("The run did not finish, so there is nothing to say here.");
  });

  it.each([".ino", ".zip"])("offers a program to copy only where it is text (%s)", async (end) => {
    const guide = JSON.parse(
      JSON.stringify(served2).replaceAll("check.ino", `check${end}`),
    ) as unknown;
    await show(guide, "program");
    expect(text()).toContain("Download");
    expect(button("Copy the program") !== undefined).toBe(end === ".ino");
  });

  it("offers the file of a made part, and a price in pounds", async () => {
    await show(served2, "print");
    expect(text()).toContain("Cut and bent parts");
    expect(text()).toContain("Aluminium, 1.5 mm");
    expect(box.querySelector('a[aria-label="Download Bracket, to cut and bend"]')).not.toBeNull();
    await show(served2, "get");
    expect(text()).toContain("3.5 GBP");
  });

  it("names the design's open points, and where the run's log shows them", async () => {
    await show(served2, "overview");
    expect(text()).toContain("Open points in this design");
    expect(text()).toContain("The stand may tip");
    expect(text()).toContain("This run's event log, line 12");
  });

  it("names what a check found after the run, apart from the run's own points and at its step", async () => {
    await show(served2, "overview");
    const found = box.querySelector(
      'section[aria-label="Open points found after the run, by a separate check of the fit"]',
    );
    expect(found?.textContent).toContain("The holes of a plate do not meet its screw");
    const own = box.querySelector('section[aria-label="Open points in this design"]');
    expect(own?.textContent).not.toContain("The holes of a plate do not meet its screw");
    expect(text()).toContain("Found after the run by a separate check of how the parts fit");
    await show(served2, "assemble&step=2");
    expect(text()).toContain("Open point, found after the run by a separate check of the fit.");
    await show(served2, "assemble&step=1");
    expect(text()).not.toContain("Open point, found after the run");
  });

  it("says of what a simulation found that it was no real robot, apart from the fit check", async () => {
    const guide = structuredClone(served2);
    guide.guide.found_after.unshift({
      ...guide.guide.found_after[0],
      what: "fell",
      title: "In a simulation the robot fell",
      text: "Keep the battery out.",
      step: null,
      source: { kind: "found_after_the_run_by_a_simulation" },
    } as never);
    await show(guide, "overview");
    const found = box.querySelector(
      'section[aria-label="Found after the run, by a simulation of the robot"]',
    );
    expect(found?.textContent).toContain("In a simulation the robot fell");
    expect(found?.textContent).not.toContain("The holes of a plate do not meet its screw");
    const fit = box.querySelector(
      'section[aria-label="Open points found after the run, by a separate check of the fit"]',
    );
    expect(fit?.textContent).not.toContain("In a simulation");
    expect(text()).toContain("Found after the run by a simulation, and not on a real robot");
  });

  it("shows a run that did not finish as that, with its wiring and no assembly", async () => {
    await show(unfinished, "overview");
    expect(text()).toContain("This run did not finish, so the design is not complete.");
    expect(text()).toContain("The module stand was never merged.");
    expect(text()).toContain("stand: not done. 2 rounds, never reviewed.");
    expect(text()).toContain("wiring: done");
    // No view of an empty build is opened.
    expect(opened).toEqual([]);
    const menu = [...box.querySelectorAll(".pg-guide-nav a")].map((one) => one.textContent);
    expect(menu).toContain("Wire");
    expect(menu).not.toContain("Assemble");
    await show(unfinished, "assemble&step=3");
    expect(text()).toContain("This guide has no assembly steps.");
    expect(opened).toEqual([]);
    await show(unfinished, "wire");
    expect(text()).toContain("Sensor power");
  });

  it("says why a section is missing, in its own place", async () => {
    const guide = structuredClone(served2) as unknown as {
      guide: { assembly: unknown[]; instances: unknown[]; missing: unknown[]; unplaced: unknown[] };
    };
    Object.assign(guide.guide, {
      found_after: [],
      assembly: [],
      unplaced: [],
      missing: [{ section: "assembly", why: ["step 1 floats"] }],
    });
    await show(guide, "assemble");
    expect(text()).toContain("This part of the guide is missing.");
    expect(text()).toContain("step 1 floats");
  });

  it.each([
    ["the last step", false, 0, true],
    ["a last step that stops", true, 0, false],
    ["a step before it", false, -1, false],
  ])("shows the way on to the next page or none at %s", async (_, stops, before, shown) => {
    const guide = structuredClone(served2);
    Object.assign(guide.guide.assembly.at(-1) ?? {}, { stops });
    await show(guide, `assemble&step=${String(guide.guide.assembly.length + before)}`);
    expect(text()).toContain("Parts for this step");
    expect(box.querySelector(".pg-guide-onward") !== null).toBe(shown);
  });

  it("says which part has no way in, what hangs, and what no wire of the design reaches", async () => {
    const guide = structuredClone(served2);
    const step = guide.guide.assembly[3] as unknown as { blocked: string[] };
    step.blocked = ["bracket"];
    const placed = guide.guide.instances.find((one) => one.id === "bracket");
    (placed as unknown as { hangs: string }).hangs = "It hangs in its wires.";
    (guide.guide as unknown as { unwired: string[] }).unwired = ["motor"];
    await show(guide, "assemble&step=4");
    expect(text()).toContain("No straight way in was found for: Bracket.");
    // What is only to be known of the drawing stands with where it comes from.
    expect(box.querySelector(".pg-guide-parts")?.textContent).not.toContain("It touches nothing");
    expect(text()).toContain("It touches nothing in the picture. It hangs in its wires.");
    await show(guide, "wire");
    expect(
      box.querySelector('[aria-label="Not in the design\'s wiring list"]')?.textContent,
    ).toContain("Motor");
  });

  it("puts a sign where a shopping line gives nothing that can be drawn", async () => {
    const guide = structuredClone(served2) as unknown as { guide: { shopping: object[] } };
    Object.assign(guide.guide.shopping[0] ?? {}, { gives: [], supplies: [] });
    await show(guide, "get");
    for (const line of box.querySelectorAll(".pg-guide-item-pictures"))
      expect(line.children.length).toBeGreaterThan(0);
  });

  it("says nothing of the kind of a guide of the first version", async () => {
    await show(served, "overview");
    expect(warnings()).toEqual([]);
    expect(text()).not.toContain("The run finished");
    expect(text()).not.toContain("Open points");
    expect(shown.at(-1)).toMatchObject({ kind: "whole" });
  });
});
