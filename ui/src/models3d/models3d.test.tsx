// @vitest-environment happy-dom
/**
 * The 3D views over the answers the server's models routes send, with a stand-in engine.
 *
 * ``api/served/models-listing.json`` and ``kit-model.json`` are those routes' own answers for a
 * model planted as the converter writes it and a kit's model read at start. A test's document
 * draws no WebGL, so the engine is a stand-in that records what the view asks of it: what is held
 * here is the screen's own part, its controls, keys, captions, part list and empty states.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { kitModel, modelFileRoute, modelsListing, type ModelFacts } from "../api/models";
import kitAnswer from "../api/served/kit-model.json";
import listing from "../api/served/models-listing.json";
import { NO_WEBGL, type ViewerEngine, type ViewerEvents, type ViewerHandle } from "./engine";
import { keyMove, ModelViewer } from "./ModelViewer";
import { PartModel } from "./PartModel";
import { RobotPanel } from "./RobotPanel";
import { partWords } from "./partNames";
import { MODEL_COPY } from "./words";
import { BUNDLED } from "../about/About";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-7";

/** A stand-in engine: every model it opens, and every move asked of it. */
function standIn(options: { readonly throws?: string } = {}) {
  const opened: { url: string; events: ViewerEvents }[] = [];
  const moves: string[] = [];
  let destroyed = 0;
  const engine: ViewerEngine = {
    open(_host, url, events) {
      if (options.throws !== undefined) throw new Error(options.throws);
      opened.push({ url, events });
      const handle: ViewerHandle = {
        orbit: (a, b) => {
          moves.push(`orbit ${String(a)} ${String(b)}`);
        },
        pan: (a, b) => {
          moves.push(`pan ${String(a)} ${String(b)}`);
        },
        zoom: (r) => {
          moves.push(`zoom ${String(r)}`);
        },
        fit: () => {
          moves.push("fit");
        },
        resize: () => undefined,
        destroy: () => {
          destroyed += 1;
        },
      };
      return handle;
    },
  };
  return {
    loader: () => Promise.resolve(engine),
    opened,
    moves,
    destroyed: () => destroyed,
  };
}

type Answer = readonly [number, unknown];
let answers: Record<string, Answer> = {};
let root: Root | null = null;

beforeEach(() => {
  answers = {};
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

async function mount(node: React.ReactNode): Promise<HTMLElement> {
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(node);
  });
  for (let i = 0; i < 8; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
  return host;
}

const text = (el: Element | null): string => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const served = (): ModelFacts => {
  const [first] = modelsListing(listing);
  if (first?.kind !== "served") throw new Error("the served listing holds a served model");
  return first.facts;
};

describe("the models answers are read as the server sends them", () => {
  it("reads the listing's served model with its parts, colours, size and deflection", () => {
    const facts = served();
    expect(facts.glbFile).toBe("plate.pmi.glb");
    expect(facts.stepFile).toBe("plate.pmi.step");
    expect(facts.parts).toEqual([{ name: "bracket", colours: ["#ff0000"], instances: 1 }]);
    expect(facts.glbSize.unit).toBe("byte");
    expect(facts.linearDeflection).toEqual({ value: 0.02, unit: "mm" });
    expect(modelFileRoute(BASE, "plate", facts.glbFile)).toBe(`${BASE}/models/plate/plate.pmi.glb`);
  });

  it("refuses a malformed line alone and keeps a refused one with its reason", () => {
    const [good] = listing.models;
    const rows = modelsListing({
      models: [
        good,
        { ...good, part: "../x" },
        { ...good, state: "refused", reason: "the model file is not the one its record names" },
      ],
    });
    expect(rows.map((r) => r.kind)).toEqual(["served", "unread", "refused"]);
    expect(rows[2]?.kind === "refused" && rows[2].reason).toBe(
      "the model file is not the one its record names",
    );
  });

  it("reads the kit's model and where its bytes are", () => {
    const kit = kitModel(kitAnswer);
    expect(kit.route).toBe("/api/kit-model/model.glb");
    expect(kit.facts.source?.url).toMatch(/^https:\/\/www\.pololu\.com\//);
  });
});

describe("one model in 3D", () => {
  it("draws through the engine, captions it plainly, and lists its parts with their colours", async () => {
    const engine = standIn();
    const host = await mount(
      <ModelViewer
        url="/m.glb"
        label="3D view of plate"
        caption="plate, as its STEP file describes it."
        facts={served()}
        engine={engine.loader}
      />,
    );
    expect(engine.opened.map((o) => o.url)).toEqual(["/m.glb"]);
    expect(text(host.querySelector("figcaption"))).toBe("plate, as its STEP file describes it.");
    const parts = host.querySelector(`ul[aria-label="${MODEL_COPY.partsTitle}"]`);
    expect(text(parts)).toContain("Bracket");
    expect(text(parts)).toContain("colour #ff0000");
    const swatch = parts?.querySelector<HTMLElement>(".pg-model-swatch");
    expect(swatch?.style.backgroundColor).not.toBe("");
    expect(text(host)).toContain(MODEL_COPY.loading);
  });

  it("keeps its controls shut until the model is drawn, then turns, zooms and fits", async () => {
    const engine = standIn();
    const host = await mount(
      <ModelViewer url="/m.glb" label="v" caption="c" facts={served()} engine={engine.loader} />,
    );
    const all = [...host.querySelectorAll<HTMLButtonElement>('[role="toolbar"] button')];
    // Icons, each named for a reader who cannot see it; the last is the help, open at once.
    expect(all.map((b) => b.getAttribute("aria-label"))).toEqual([
      "Turn left",
      "Turn right",
      "Tilt up",
      "Tilt down",
      "Zoom in",
      "Zoom out",
      "Fit",
      MODEL_COPY.helpButton,
    ]);
    const buttons = all.slice(0, 7);
    expect(buttons.every((b) => b.querySelector(".pg-icon") !== null && text(b) === "")).toBe(true);
    expect(buttons.every((b) => b.disabled)).toBe(true);
    act(() => {
      engine.opened[0]?.events.onLoaded();
    });
    expect(buttons.every((b) => !b.disabled)).toBe(true);
    expect(text(host.querySelector('[role="status"]'))).toBe("");
    act(() => {
      buttons[0]?.click();
      buttons[4]?.click();
      buttons[6]?.click();
    });
    expect(engine.moves).toEqual(["orbit -15 0", "zoom 0.15", "fit"]);
  });

  it("is reached by Tab and moved by keys: arrows turn, Shift moves, + and - zoom, F fits", async () => {
    const engine = standIn();
    const host = await mount(
      <ModelViewer url="/m.glb" label="v" caption="c" facts={served()} engine={engine.loader} />,
    );
    const stage = host.querySelector<HTMLElement>('[role="application"]');
    expect(stage?.tabIndex).toBe(0);
    expect(stage?.getAttribute("aria-label")).toBe("v");
    act(() => {
      engine.opened[0]?.events.onLoaded();
    });
    for (const [key, shiftKey] of [
      ["ArrowRight", false],
      ["ArrowRight", true],
      ["+", false],
      ["-", false],
      ["f", false],
      ["q", false],
    ] as const)
      act(() => {
        stage?.dispatchEvent(new KeyboardEvent("keydown", { key, shiftKey, bubbles: true }));
      });
    expect(engine.moves).toEqual(["orbit 15 0", "pan 1 0", "zoom 0.15", "zoom -0.15", "fit"]);
    expect(keyMove("q", false)).toBeUndefined();
  });

  it("says why when the browser cannot draw in 3D, and still lists the parts", async () => {
    const engine = standIn({ throws: NO_WEBGL });
    const host = await mount(
      <ModelViewer url="/m.glb" label="v" caption="c" facts={served()} engine={engine.loader} />,
    );
    expect(text(host.querySelector('[role="status"]'))).toContain(NO_WEBGL);
    expect(text(host)).toContain("Bracket");
  });

  it("gives the drawing back when it is taken off the page", async () => {
    const engine = standIn();
    await mount(
      <ModelViewer url="/m.glb" label="v" caption="c" facts={served()} engine={engine.loader} />,
    );
    act(() => {
      root?.unmount();
    });
    root = null;
    expect(engine.destroyed()).toBe(1);
  });
});

describe("a part's 3D view beside its sheet", () => {
  it("shows the part's served model from its route, captioned as not for measuring", async () => {
    answers[`${BASE}/models`] = [200, listing];
    const engine = standIn();
    const host = await mount(<PartModel base={BASE} part="plate" engine={engine.loader} />);
    expect(engine.opened.map((o) => o.url)).toEqual([`${BASE}/models/plate/plate.pmi.glb`]);
    expect(text(host.querySelector("figcaption"))).toBe(
      "Plate: to look at, not to measure; the sheet has the sizes.",
    );
    expect(text(host.querySelector(".pg-model-tag"))).toBe("Designed by this run");
  });

  it("says there is none yet for a part with no model", async () => {
    answers[`${BASE}/models`] = [200, listing];
    const engine = standIn();
    const host = await mount(<PartModel base={BASE} part="other" engine={engine.loader} />);
    expect(engine.opened).toEqual([]);
    expect(text(host)).toContain(MODEL_COPY.noneTitle);
  });

  it("says why a refused model is not shown, and draws nothing", async () => {
    const [good] = listing.models;
    answers[`${BASE}/models`] = [
      200,
      { models: [{ ...good, state: "refused", reason: "the STEP file beside it is not the one" }] },
    ];
    const engine = standIn();
    const host = await mount(<PartModel base={BASE} part="plate" engine={engine.loader} />);
    expect(engine.opened).toEqual([]);
    expect(text(host)).toContain("the STEP file beside it is not the one");
  });
});

describe("the robot in 3D", () => {
  it("shows the kit as Pololu models it beside the run's own part, each labelled, never one on the other", async () => {
    answers["/api/kit-model"] = [200, kitAnswer];
    answers[`${BASE}/models`] = [200, listing];
    const engine = standIn();
    const host = await mount(<RobotPanel base={BASE} engine={engine.loader} />);
    expect(engine.opened.map((o) => o.url).sort()).toEqual(
      ["/api/kit-model/model.glb", `${BASE}/models/plate/plate.pmi.glb`].sort(),
    );
    const panel = host.querySelector('section[aria-label="The robot in 3D"]');
    const figures = [...(panel?.querySelectorAll("figure") ?? [])];
    expect(figures.map((f) => text(f.querySelector(".pg-model-tag")))).toEqual([
      "Kit, as Pololu models it",
      "Designed by this run",
    ]);
    // Two drawings, one model each: the run's part is shown beside the kit, not placed on it.
    expect(figures.every((f) => f.querySelectorAll('[role="application"]').length === 1)).toBe(
      true,
    );
    expect(text(panel)).toContain("not placed on it");
    expect(text(figures[1] ?? null)).toContain("the run chose no mounting position");
  });

  it("shows the run's parts alone, and says so, when no kit model was named", async () => {
    answers[`${BASE}/models`] = [200, listing];
    const engine = standIn();
    const host = await mount(<RobotPanel base={BASE} engine={engine.loader} />);
    expect(engine.opened.map((o) => o.url)).toEqual([`${BASE}/models/plate/plate.pmi.glb`]);
    expect(text(host)).toContain(MODEL_COPY.robotLedeNoKit);
    expect(text(host)).not.toContain("Kit, as Pololu models it");
  });

  it("says no part has a 3D view yet when the run has none", async () => {
    answers["/api/kit-model"] = [200, kitAnswer];
    answers[`${BASE}/models`] = [200, { folder: "drawings", models: [] }];
    const engine = standIn();
    const host = await mount(<RobotPanel base={BASE} engine={engine.loader} />);
    expect(text(host)).toContain(MODEL_COPY.noPartsTitle);
    expect(engine.opened.map((o) => o.url)).toEqual(["/api/kit-model/model.glb"]);
  });
});

describe("the run's 3D views the server did not serve", () => {
  it("are listed with their reason, and never told as views not made yet", async () => {
    const [good] = listing.models;
    answers[`${BASE}/models`] = [
      200,
      {
        models: [
          { ...good, state: "refused", reason: "the part was drawn again since" },
          { part: "plate", state: "unknown" },
        ],
      },
    ];
    const host = await mount(<RobotPanel base={BASE} engine={standIn().loader} />);
    expect(text(host)).not.toContain(MODEL_COPY.noPartsTitle);
    expect(text(host)).toContain("These 2 3D views are not shown:");
    expect(text(host)).toContain("Plate: the part was drawn again since");
    expect(text(host)).toContain(MODEL_COPY.unreadRow);
  });

  it("are listed beside the ones it did serve", async () => {
    const [good] = listing.models;
    answers[`${BASE}/models`] = [
      200,
      { models: [good, { ...good, part: "arm", state: "refused", reason: "changed" }] },
    ];
    const engine = standIn();
    const host = await mount(<RobotPanel base={BASE} engine={engine.loader} />);
    expect(engine.opened.map((o) => o.url)).toEqual([`${BASE}/models/plate/plate.pmi.glb`]);
    expect(text(host)).toContain("Arm: changed");
  });
});

describe("the views say little under each drawing, and keep the rest folded", () => {
  it("names the kit's and the run's parts in plain words", () => {
    expect(partWords("wheel_black", 2)).toBe("Wheels (2)");
    expect(partWords("chassis")).toBe("Chassis");
    expect(partWords("battery-cover")).toBe("Battery cover");
    expect(partWords("bal01a01")).toBe("Control board");
    expect(partWords("sensor_bracket")).toBe("Sensor bracket");
    expect(partWords("left_motor-mount")).toBe("Left motor mount");
    expect(partWords("bracket", 3)).toBe("Bracket (3)");
  });

  it("keeps the file's name, size, triangles and deflection in a Details fold, not in the caption", async () => {
    const engine = standIn();
    const host = await mount(
      <ModelViewer
        url="/m.glb"
        label="v"
        caption="one line"
        facts={served()}
        more={<p>published elsewhere</p>}
        engine={engine.loader}
      />,
    );
    const details = host.querySelector("details");
    expect(text(details?.querySelector("summary") ?? null)).toBe("Details");
    expect(details?.open).toBe(false);
    for (const said of [
      "plate.pmi.glb",
      "plate.pmi.step",
      "1 triangles",
      "0.02",
      "published elsewhere",
    ])
      expect(text(details ?? null)).toContain(said);
    expect(text(host.querySelector("figcaption"))).toBe("one line");
    const outside = text(host).replace(text(details ?? null), "");
    expect(outside).not.toContain("plate.pmi.glb");
    // The help is in the page only behind its button (the next row).
    expect(host.querySelector<HTMLElement>("p[hidden]")?.textContent).toBe(MODEL_COPY.hint);
  });

  it("shows how to move the view only when its ? button is pressed", async () => {
    const engine = standIn();
    const host = await mount(
      <ModelViewer url="/m.glb" label="v" caption="c" facts={served()} engine={engine.loader} />,
    );
    const help = host.querySelector<HTMLButtonElement>(
      `button[aria-label="${MODEL_COPY.helpButton}"]`,
    );
    const hint = host.querySelector<HTMLElement>(
      `#${CSS.escape(help?.getAttribute("aria-controls") ?? "")}`,
    );
    expect(text(help)).toBe("?");
    expect(hint?.hidden).toBe(true);
    act(() => {
      help?.click();
    });
    expect(help?.getAttribute("aria-expanded")).toBe("true");
    expect(hint?.hidden).toBe(false);
    expect(text(hint ?? null)).toBe(MODEL_COPY.hint);
  });

  it("lists the licence of every library the 3D engine's chunk carries", () => {
    const names = BUNDLED.map((b) => b.name.split(",")[0]);
    for (const library of [
      "Online 3D Viewer's engine",
      "three.js",
      "fflate",
      "Chevrotain",
      "regexp-to-ast",
    ])
      expect(names).toContain(library);
    const chevrotain = BUNDLED.find((b) => b.name.startsWith("Chevrotain"));
    expect(chevrotain?.licence).toBe("Apache License 2.0");
    expect(chevrotain?.text).toContain("Apache License");
    expect(chevrotain?.text).toContain("Version 2.0, January 2004");
  });
});
