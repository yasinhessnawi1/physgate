// @vitest-environment happy-dom
/**
 * The what-if section, held to the answers the server's two routes really send: the form and one
 * what-if in ``served/``, each as the route wrote it. The reader refuses a what-if under another
 * label, in another format, or whose base is not its own trace for trace; the section shows a
 * sentence and no form for a run with no export; and one what-if is drawn under the server's
 * label, marked, with what was changed and what the base rests on.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ShapeError } from "../../../api/client";
import servedForm from "../../../api/served/what-if-form.json";
import servedRun from "../../../api/served/what-if-run.json";
import {
  carriesNumber,
  ChangesError,
  changesSegment,
  formRoute,
  WHAT_IF_FORMAT,
  WHAT_IF_LABEL,
  whatIfForm,
  whatIfRoute,
  whatIfRun,
} from "../../../api/whatif";
import { unitLabel } from "../../../design/quantity";
import { exportSource, plotsOf } from "./plots";
import { WhatIfResult, WhatIfSection } from "./WhatIfSection";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-series-observe";
const NO_EXPORT =
  "No whole-design export lies beside this run, so there is no model of its design to step.";
const NOT_THIS_RUNS =
  "the export beside this run is not this run's: its record names another commit";

/** A deep copy of a served answer, to change one field of it. */
const copy = <T,>(value: T): T => structuredClone(value);

const text = (el: Element | null | undefined) => (el?.textContent ?? "").replace(/\s+/g, " ");

describe("the form route's answer", () => {
  it("lists each parameter the server offers, with its unit, its group and its domain", () => {
    const form = whatIfForm(servedForm);
    if (form.kind !== "offered") throw new Error("the served form offers parameters");
    expect(form.parameters.map((p) => [p.name, p.current.unit, p.group])).toEqual(
      servedForm.parameters.map((p) => [p.name, p.unit, p.group]),
    );
    expect(form.parameters.length).toBeGreaterThan(8);
    for (const p of form.parameters) {
      expect(p.current.unit.trim()).not.toBe("");
      expect(p.domain.trim()).not.toBe("");
    }
    expect(form.parameters.find((p) => p.name === "k_theta")?.current).toEqual({
      value: -1.03529,
      unit: "1/rad",
    });
    expect(form.mostChanges).toBe(servedForm.most_changes.value);
    expect(form.label).toBe(servedForm.label);
    expect(form.restsOn).toBe(servedForm.rests_on);
    expect(form.plant).toBe(servedForm.plant);
    expect(form.plant).toContain("frozen plant v0");
    expect(form.plant).toContain("not this run's own model");
    expect(form.lane).toBe(servedForm.lane);
    expect(form.lane).toContain("nominal lane");
    expect(form.figures).toBe(servedForm.figures);
    expect(form.lawCommit).toBe(servedForm.source.export_record.law_commit);
  });

  it("is refused without the sentence on its plant, its lane or what its numbers are given to", () => {
    for (const key of ["plant", "lane", "figures"] as const) {
      const without = copy(servedForm) as unknown as Record<string, unknown>;
      expect(() => whatIfForm({ ...without, [key]: undefined }), key).toThrow(ShapeError);
      expect(() => whatIfForm({ ...without, [key]: " " }), key).toThrow(ShapeError);
    }
  });

  it("is no form for a run with no export, and none for an export the server refuses", () => {
    expect(whatIfForm({ export: false, why: NO_EXPORT })).toEqual({ kind: "none", why: NO_EXPORT });
    expect(
      whatIfForm({ export: true, refused: { error: NOT_THIS_RUNS, kind: "not_the_sealed_bytes" } }),
    ).toEqual({ kind: "refused", error: NOT_THIS_RUNS });
  });

  it("is refused under another label, with a parameter that has no unit, or with none", () => {
    expect(() => whatIfForm({ ...copy(servedForm), label: "A result of the design" })).toThrow(
      ShapeError,
    );
    const bare = copy(servedForm) as { parameters: { unit?: string }[] };
    delete bare.parameters[0]?.unit;
    expect(() => whatIfForm(bare)).toThrow(ShapeError);
    expect(() => whatIfForm({ ...copy(servedForm), parameters: [] })).toThrow(ShapeError);
    expect(() => whatIfForm({ export: true })).toThrow(ShapeError);
    expect(() => whatIfForm({ export: false })).toThrow(ShapeError);
  });
});

describe("the changes of one what-if", () => {
  it("are one path segment, name=value by commas, each value as typed", () => {
    const segment = changesSegment(
      [
        { name: "k_theta", value: "-1.2" },
        { name: "plant_wheel_radius", value: "0.045" },
      ],
      8,
    );
    expect(segment).toBe("k_theta=-1.2,plant_wheel_radius=0.045");
    expect(changesSegment([{ name: "leak", value: "1e-3" }], 8)).toBe("leak=1e-3");
    expect(formRoute(BASE)).toBe(`${BASE}/what-if`);
    expect(whatIfRoute(BASE, segment)).toBe(
      `${BASE}/what-if/k_theta%3D-1.2%2Cplant_wheel_radius%3D0.045`,
    );
    // The whole of it is one segment: no separator of the path is left in it.
    expect(whatIfRoute(BASE, segment).slice(`${BASE}/what-if/`.length)).not.toMatch(/[/=,]/);
  });

  it("carry a decimal number and nothing else", () => {
    for (const typed of ["-1.2", "0.045", "1e-3", "+2", ".5", "3.", "1E+6"])
      expect(carriesNumber(typed), typed).toBe(true);
    for (const typed of ["", " ", "1,2", "1.2 m", "0x10", "NaN", "Infinity", "1e", "--1", "1/2"])
      expect(carriesNumber(typed), typed).toBe(false);
  });

  it("are refused before anything is asked: none, too many, a name twice, a value no number", () => {
    const one = { name: "k_theta", value: "-1.2" };
    expect(() => changesSegment([], 8)).toThrow(ChangesError);
    expect(() => changesSegment([one, { name: "leak", value: "1" }], 1)).toThrow(ChangesError);
    expect(() => changesSegment([one, one], 8)).toThrow(ChangesError);
    expect(() => changesSegment([{ name: "k_theta", value: "a lot" }], 8)).toThrow(ChangesError);
    expect(() => changesSegment([{ name: "k_theta,leak=1", value: "1" }], 8)).toThrow(ChangesError);
  });
});

describe("one what-if record", () => {
  it("is read as served: what was changed, the base and the what-if trace for trace", () => {
    const run = whatIfRun(servedRun);
    expect(run.label).toBe(WHAT_IF_LABEL);
    expect(servedRun.format).toBe(WHAT_IF_FORMAT);
    expect(run.changed).toEqual(servedRun.changed);
    expect(run.restsOn).toBe(servedRun.base.rests_on);
    expect(run.traces.map((t) => [t.name, t.unit])).toEqual([
      ["tilt", "rad"],
      ["ground_speed", "m/s"],
      ["command", "1"],
    ]);
    expect(run.base.map((t) => [t.name, t.unit])).toEqual(run.traces.map((t) => [t.name, t.unit]));
    for (const trace of [...run.base, ...run.traces])
      expect(trace.values.length).toBe(run.x.values.length);
    expect(run.baseNumbers.steadySpeed).toEqual(servedRun.base.numbers.steady_speed);
    expect(run.numbers.peakTiltAfterPush).toEqual(servedRun.numbers.peak_tilt_after_push);
    expect(run.numbers.fellAt).toBeNull();
    expect(run.numbers.updatesBeyondTheLimit).toEqual({ value: 0, unit: "count" });
  });

  it("is refused under a changed label, and in another format", () => {
    expect(() => whatIfRun({ ...copy(servedRun), label: `${WHAT_IF_LABEL} ` })).toThrow(ShapeError);
    expect(() => whatIfRun({ ...copy(servedRun), label: "A result of the design." })).toThrow(
      ShapeError,
    );
    const unlabelled = copy(servedRun) as { label?: string };
    delete unlabelled.label;
    expect(() => whatIfRun(unlabelled)).toThrow(ShapeError);
    expect(() => whatIfRun({ ...copy(servedRun), format: "whatif_whole_design.v2" })).toThrow(
      ShapeError,
    );
    expect(() => whatIfRun({ ...copy(servedRun), format: "physgate-series/1" })).toThrow(
      ShapeError,
    );
  });

  it("is refused when the base's traces are not the what-if's, by name, unit, order and length", () => {
    const changed = (change: (run: typeof servedRun) => void) => {
      const run = copy(servedRun);
      change(run);
      return () => whatIfRun(run);
    };
    expect(
      changed((run) => {
        const first = run.base.traces[0];
        if (first !== undefined) first.name = "tilt_recorded";
      }),
    ).toThrow(ShapeError);
    expect(
      changed((run) => {
        const first = run.base.traces[0];
        if (first !== undefined) first.unit = "deg";
      }),
    ).toThrow(ShapeError);
    expect(
      changed((run) => {
        run.base.traces.reverse();
      }),
    ).toThrow(ShapeError);
    expect(
      changed((run) => {
        run.base.traces.pop();
      }),
    ).toThrow(ShapeError);
    expect(
      changed((run) => {
        run.base.traces[1]?.values.pop();
      }),
    ).toThrow(ShapeError);
    expect(
      changed((run) => {
        run.traces[2]?.values.pop();
      }),
    ).toThrow(ShapeError);
    // As served, it is read.
    expect(changed(() => undefined)).not.toThrow();
  });

  it("is refused with a number that has no unit, and with nothing changed", () => {
    const bare = copy(servedRun) as unknown as { numbers: { steady_speed: unknown } };
    bare.numbers.steady_speed = 1.228;
    expect(() => whatIfRun(bare)).toThrow(ShapeError);
    expect(() => whatIfRun({ ...copy(servedRun), changed: [] })).toThrow(ShapeError);
  });

  it("is one plot per trace, the base solid and the what-if dashed, in the trace's own unit", () => {
    const run = whatIfRun(servedRun);
    const plots = plotsOf(run, exportSource("r-1", run.lawCommit));
    expect(plots.map((p) => p.title)).toEqual(["Tilt", "Ground speed", "Command"]);
    for (const [i, plot] of plots.entries()) {
      expect(plot.spec.series.map((s) => s.whatIf === true)).toEqual([false, true]);
      expect(plot.spec.series.map((s) => s.unit)).toEqual([plot.spec.y.unit, plot.spec.y.unit]);
      expect(plot.spec.series[0]?.y).toBe(run.base[i]?.values);
      expect(plot.spec.series[1]?.y).toBe(run.traces[i]?.values);
      expect(plot.spec.xValues).toBe(run.x.values);
      expect(plot.summary).toContain("computed here from the export's unchanged values");
      expect(plot.summary).toContain("not recorded");
    }
  });
});

// -- the section as drawn --------------------------------------------------------------------------

type Answer = readonly [number, unknown];

let answers: Record<string, Answer> = {};
let asked: { path: string; method: string }[] = [];
let held: { path: string; release: () => void } | null = null;
let root: Root | null = null;

const K_THETA = `${BASE}/what-if/k_theta%3D-1.2`;
const TWO = `${BASE}/what-if/k_theta%3D-1.2%2Cplant_wheel_radius%3D0.045`;

beforeEach(() => {
  asked = [];
  held = null;
  answers = { [`${BASE}/what-if`]: [200, servedForm], [TWO]: [200, servedRun] };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: { method?: string }) => {
      asked.push({ path: input, method: init?.method ?? "GET" });
      const [status, body] = answers[input] ?? [404, { error: "no such route" }];
      const response = () => new Response(JSON.stringify(body), { status });
      if (held?.path === input)
        return new Promise<Response>((resolve) => {
          if (held !== null)
            held.release = () => {
              resolve(response());
            };
        });
      return Promise.resolve(response());
    }),
  );
  // The page has no canvas here: uPlot draws into one that accepts every call and draws nothing.
  const context = new Proxy(
    {},
    { get: (_t, key) => (key === "measureText" ? () => ({ width: 10 }) : () => undefined) },
  );
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as never);
  vi.stubGlobal(
    "Path2D",
    class {
      moveTo() {}
      lineTo() {}
      rect() {}
      arc() {}
      closePath() {}
      bezierCurveTo() {}
      addPath() {}
    },
  );
});

afterEach(() => {
  held?.release();
  act(() => {
    root?.unmount();
  });
  root = null;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

async function settle() {
  for (let i = 0; i < 8; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
}

async function mount(): Promise<HTMLElement> {
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(<WhatIfSection base={BASE} runId="r-observe" />);
  });
  await settle();
  return host;
}

const option = (host: Element, name: string) =>
  host.querySelector(`.pg-wi-option[data-parameter="${name}"]`);

function pick(host: Element, name: string) {
  act(() => {
    option(host, name)?.querySelector<HTMLInputElement>('input[type="checkbox"]')?.click();
  });
}

/** Type ``value`` into the new-value field of ``name``, as a person's keys would. */
function type(host: Element, name: string, value: string) {
  const input = option(host, name)?.querySelector<HTMLInputElement>(".pg-field input");
  expect(input ?? null, `the new-value field of ${name}`).not.toBeNull();
  if (input === null || input === undefined) return;
  // React reads a field's value through the prototype's setter, so a test types through it.
  // eslint-disable-next-line @typescript-eslint/unbound-method -- called with the field below
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  act(() => {
    set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function compute(host: Element) {
  act(() => {
    host
      .querySelector("form.pg-wi-form")
      ?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
  await settle();
}

const MARKS = ".pg-whatif, .pg-banner-whatif, .pg-plot-whatif, .pg-quantity-whatif";
const runs = () => asked.filter((a) => a.path.startsWith(`${BASE}/what-if/`)).map((a) => a.path);

describe("the section for a run with no export, or with one refused", () => {
  it("shows the route's sentence alone: no form, no what-if element, nothing to press", async () => {
    answers[`${BASE}/what-if`] = [200, { export: false, why: NO_EXPORT }];
    const host = await mount();
    expect(text(host)).toBe(NO_EXPORT);
    expect(host.querySelector(`form, input, button, .pg-wi, ${MARKS}`)).toBeNull();
    expect(host.textContent).not.toMatch(/what-if/i);
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it("shows why the export is refused, and no form", async () => {
    answers[`${BASE}/what-if`] = [
      200,
      { export: true, refused: { error: NOT_THIS_RUNS, kind: "not_the_sealed_bytes" } },
    ];
    const host = await mount();
    expect(text(host)).toBe(
      "The export beside this run is not shown. The export beside this run is not this run's: its record names another commit.",
    );
    expect(host.querySelector(`form, input, button, .pg-wi, ${MARKS}`)).toBeNull();
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it("says the form could not be read, in neutral ink, and offers to read it again", async () => {
    answers[`${BASE}/what-if`] = [200, { ...copy(servedForm), label: "A result of the design" }];
    const host = await mount();
    expect(text(host)).toContain("Whether this run has an exported design could not be read");
    expect(host.querySelector(`form, input, ${MARKS}`)).toBeNull();
    expect(host.querySelector('[role="alert"]')).toBeNull();
    expect(text(host.querySelector("button"))).toBe("Read again");
  });
});

describe("the form over a run's export", () => {
  it("lists each parameter under its group, with its value and unit as exported and its domain", async () => {
    const host = await mount();
    expect(text(host.querySelector("h2"))).toBe("What-if on this run's exported design");
    expect([...host.querySelectorAll("legend")].map(text)).toEqual([
      "The exported law's coefficients",
      "The plant's parameters",
    ]);
    const options = [...host.querySelectorAll(".pg-wi-option")];
    expect(options.map((o) => o.getAttribute("data-parameter"))).toEqual([
      ...servedForm.parameters.filter((p) => p.group === "law").map((p) => p.name),
      ...servedForm.parameters.filter((p) => p.group === "plant").map((p) => p.name),
    ]);
    for (const p of servedForm.parameters) {
      const row = option(host, p.name);
      expect(text(row?.querySelector(".pg-quantity-value")), p.name).toBe(String(p.value));
      expect(text(row?.querySelector(".pg-quantity-unit")), p.name).toBe(unitLabel(p.unit));
      // The domain is the server's own words, as a sentence.
      expect(text(row).toLowerCase(), p.name).toContain(p.domain.toLowerCase());
      // Words lead, the name follows as an id, and the checkbox is named by both.
      const box = row?.querySelector('input[type="checkbox"]');
      expect(text(box?.closest("label")), p.name).toMatch(new RegExp(`^[A-Z].* ?${p.name}$`));
    }
    // Every value sits inside an element that names its source, and nothing is a what-if yet.
    expect(
      [...host.querySelectorAll(".pg-quantity")].filter((q) => q.closest("[data-source]") === null),
    ).toEqual([]);
    expect(host.querySelector(MARKS)).toBeNull();
    expect(asked).toEqual([{ path: `${BASE}/what-if`, method: "GET" }]);
    // Which plant, and which lane, in the server's words, before anything is picked.
    expect(text(host.querySelector(".pg-wi-plant"))).toBe(servedForm.plant);
    expect(text(host.querySelector(".pg-wi-lane"))).toBe(servedForm.lane);
  });

  it("asks for nothing until a parameter is picked and its value is a number, and says which", async () => {
    const host = await mount();
    await compute(host);
    expect(text(host)).toContain("Pick at least one parameter to change.");
    pick(host, "k_theta");
    const field = option(host, "k_theta")?.querySelector<HTMLInputElement>(".pg-field input");
    expect(text(host.querySelector(`label[for="${field?.id ?? ""}"]`))).toBe(
      "New value of k theta, in 1/rad",
    );
    type(host, "k_theta", "a lot");
    await compute(host);
    expect(field?.getAttribute("aria-invalid")).toBe("true");
    expect(text(option(host, "k_theta"))).toContain("Write a decimal number");
    expect(runs()).toEqual([]);
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it("lets no more be picked than the most one what-if may change", async () => {
    answers[`${BASE}/what-if`] = [
      200,
      { ...copy(servedForm), most_changes: { value: 2, unit: "count" } },
    ];
    const host = await mount();
    expect(text(host)).toContain("At most 2 parameters can be changed in one what-if.");
    pick(host, "k_theta");
    pick(host, "k_phi");
    const boxes = [...host.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')];
    expect(boxes.filter((b) => b.checked).length).toBe(2);
    expect(boxes.filter((b) => !b.checked).every((b) => b.disabled)).toBe(true);
    pick(host, "k_phi");
    expect(boxes.some((b) => b.disabled)).toBe(false);
  });
});

describe("one what-if, asked for and drawn", () => {
  async function computed(): Promise<HTMLElement> {
    const host = await mount();
    pick(host, "k_theta");
    type(host, "k_theta", "-1.2");
    pick(host, "plant_wheel_radius");
    type(host, "plant_wheel_radius", " 0.045 ");
    await compute(host);
    return host;
  }

  it("is one read of the route its changes name, and says it is waiting while it waits", async () => {
    held = { path: TWO, release: () => undefined };
    const host = await computed();
    expect(runs()).toEqual([TWO]);
    expect(asked.every((a) => a.method === "GET")).toBe(true);
    expect(text(host.querySelector('[aria-busy="true"]'))).toBe("Reading the what-if…");
    expect(host.querySelector(".pg-wi-result")).toBeNull();
    held.release();
    await settle();
    expect(host.querySelector('[aria-busy="true"]')).toBeNull();
    expect(host.querySelector(".pg-wi-result")).not.toBeNull();
  });

  it("is shown under the server's label as sent, marked, and said not to be a result", async () => {
    const host = await computed();
    const result = host.querySelector(".pg-wi-result");
    expect(text(result?.querySelector(".pg-banner-whatif .pg-banner-title"))).toBe(servedRun.label);
    expect(result?.firstElementChild?.classList.contains("pg-banner-whatif")).toBe(true);
    expect(text(result?.querySelector(".pg-whatif"))).toBe("What-if");
    expect(text(result)).toContain("what-if, not a result of the design");
    expect(host.querySelector('[role="alert"]')).toBeNull();
    // Nothing of it is a verdict, and nothing acts.
    expect(host.querySelector('[class*="pg-verdict"], .pg-btn-act, .pg-btn-reject')).toBeNull();
  });

  it("shows each changed parameter from its exported value to the new one, with units", async () => {
    const host = await computed();
    const rows = [...host.querySelectorAll(".pg-wi-changed")];
    expect(rows.map((r) => r.getAttribute("data-parameter"))).toEqual([
      "k_theta",
      "plant_wheel_radius",
    ]);
    const figures = (row: Element | undefined) =>
      [...(row?.querySelectorAll(".pg-quantity") ?? [])].map((q) => [
        text(q.querySelector(".pg-quantity-value")),
        text(q.querySelector(".pg-quantity-unit")),
        q.classList.contains("pg-quantity-whatif"),
      ]);
    expect(figures(rows[0])).toEqual([
      ["-1.03529", "1/rad", false],
      ["-1.2", "1/rad", true],
    ]);
    expect(figures(rows[1])).toEqual([
      ["0.04", "m", false],
      ["0.045", "m", true],
    ]);
    expect(text(rows[0])).toMatch(/^K theta ?k_theta ?from/);
  });

  it("shows what the base rests on in full, and says the base is computed, not recorded", async () => {
    const host = await computed();
    const result = host.querySelector(".pg-wi-result");
    expect(text(result?.querySelector(".pg-wi-rests"))).toBe(servedRun.base.rests_on);
    expect(text(result)).toContain("The base is computed, not recorded");
    expect(text(result)).toContain("It is not a recording of the run.");
  });

  it("draws one dashed plot per trace, one at a time, each with its source, and the numbers of both side by side", async () => {
    const host = await computed();
    const tabs = [...host.querySelectorAll<HTMLButtonElement>('.pg-wi-result [role="tab"]')];
    expect(tabs.map((t) => text(t))).toEqual(["Tilt", "Ground speed", "Command"]);
    const commit = servedRun.source.export_record.law_commit;
    for (const [i, tab] of tabs.entries()) {
      act(() => {
        tab.click();
      });
      const plots = [...host.querySelectorAll("figure.pg-plot")];
      expect(plots.map((p) => text(p.querySelector(".pg-plot-title")))).toEqual([
        ["Tilt", "Ground speed", "Command"][i],
      ]);
      expect(plots[0]?.classList.contains("pg-plot-whatif")).toBe(true);
      expect(plots[0]?.querySelector(".pg-plot-canvas")).not.toBeNull();
      expect(plots[0]?.getAttribute("data-source")).toBe(
        `whole-design export of run r-observe@${commit}`,
      );
    }
    // Each thumbnail draws the base solid and the what-if dashed.
    expect(
      [...(tabs[0]?.querySelectorAll("polyline") ?? [])].map(
        (l) => (l as unknown as HTMLElement).style.strokeDasharray,
      ),
    ).toEqual(["", "4 3"]);
    const rows = [...host.querySelectorAll("table.pg-wi-numbers tbody tr")];
    expect(rows.length).toBe(4);
    const cells = (row: Element | undefined) => [...(row?.querySelectorAll("td") ?? [])].map(text);
    expect(cells(rows[0])).toEqual([
      `${String(servedRun.base.numbers.steady_speed.value)}m/s`,
      `${String(servedRun.numbers.steady_speed.value)}m/s`,
    ]);
    expect(cells(rows[1])).toEqual([
      `${String(servedRun.base.numbers.peak_tilt_after_push.value)}deg`,
      `${String(servedRun.numbers.peak_tilt_after_push.value)}deg`,
    ]);
    expect(cells(rows[2])).toEqual(["It did not fall.", "It did not fall."]);
    expect(cells(rows[3])).toEqual(["0count", "0count"]);
    // What the numbers are given to, in the server's words, by the numbers' table.
    const table = host.querySelector("table.pg-wi-numbers");
    expect(text(table?.parentElement?.querySelector(".pg-wi-figures"))).toBe(servedForm.figures);
    // Every value, the form's and the what-if's, sits inside an element that names its source.
    expect(
      [...host.querySelectorAll(".pg-quantity")].filter((q) => q.closest("[data-source]") === null),
    ).toEqual([]);
  });

  it("a what-if that fell says so in words, with when, and a number the fall left empty as none", () => {
    const fell = copy(servedRun) as unknown as {
      numbers: Record<string, { value: number; unit: string } | null>;
    };
    fell.numbers.fell_at = { value: 3.25, unit: "s" };
    fell.numbers.steady_speed = null;
    fell.numbers.peak_tilt_after_push = null;
    const host = document.createElement("main");
    document.body.append(host);
    root = createRoot(host);
    act(() => {
      root?.render(
        <WhatIfResult run={whatIfRun(fell)} runId="r-observe" figures={servedForm.figures} />,
      );
    });
    const rows = [...host.querySelectorAll("table.pg-wi-numbers tbody tr")];
    const changed = (i: number) => text(rows[i]?.querySelectorAll("td")[1]);
    expect(changed(0)).toBe("None: it fell first.");
    expect(changed(1)).toBe("None: it fell before the push.");
    expect(changed(2)).toBe("It fell at3.25s");
    expect(text(rows[2]?.querySelectorAll("td")[0])).toBe("It did not fall.");
  });

  it("a change the server refuses is its sentence, in neutral ink, and nothing is drawn", async () => {
    answers[K_THETA] = [
      422,
      { error: "k_theta is outside its domain: at most 1e+06 in size", kind: "outside_domain" },
    ];
    const host = await mount();
    pick(host, "k_theta");
    type(host, "k_theta", "-1.2");
    await compute(host);
    expect(runs()).toEqual([K_THETA]);
    expect(text(host.querySelector(".pg-wi-said"))).toBe(
      "This what-if was refused. k_theta is outside its domain: at most 1e+06 in size.",
    );
    expect(host.querySelector(`.pg-wi-result, figure, ${MARKS}`)).toBeNull();
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it("a busy server is said to be busy, and asking again asks the same route again", async () => {
    answers[K_THETA] = [503, { error: "another what-if is being computed", kind: "busy" }];
    const host = await mount();
    pick(host, "k_theta");
    type(host, "k_theta", "-1.2");
    await compute(host);
    expect(text(host.querySelector(".pg-wi-said"))).toContain(
      "Another what-if is being computed. Ask again when it has answered.",
    );
    expect(host.querySelector(".pg-wi-result")).toBeNull();
    answers[K_THETA] = [200, { ...copy(servedRun), changed: [servedRun.changed[0]] }];
    const again = [...host.querySelectorAll("button")].find((b) => text(b) === "Ask again");
    act(() => {
      again?.click();
    });
    await settle();
    expect(runs()).toEqual([K_THETA, K_THETA]);
    expect(host.querySelectorAll(".pg-wi-changed").length).toBe(1);
  });

  it("an answer under another label is not drawn: the page says it could not be read", async () => {
    answers[K_THETA] = [200, { ...copy(servedRun), label: "A result of the design." }];
    const host = await mount();
    pick(host, "k_theta");
    type(host, "k_theta", "-1.2");
    await compute(host);
    expect(text(host.querySelector(".pg-wi-said"))).toContain("The what-if could not be read");
    expect(host.querySelector(`.pg-wi-result, figure, ${MARKS}`)).toBeNull();
  });
});
