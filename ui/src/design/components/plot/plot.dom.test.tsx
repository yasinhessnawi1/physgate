// @vitest-environment happy-dom
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChartStrip } from "./ChartStrip";
import { SeriesKey } from "./Legend";
import { PAGE_ROWS, Plot, plotOptions, type PlotSpec, PlotTable, seriesColourVar } from "./Plot";
import { PlotFrame } from "./PlotFrame";
import { Sparkline } from "./Sparkline";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Fixture data only: made-up values, no record. */
function spec(rows: number): PlotSpec {
  const xs = Array.from({ length: rows }, (_, i) => i / 1000);
  return {
    title: "Fixture",
    x: { label: "time", unit: "s", scale: "linear" },
    xValues: xs,
    y: { label: "position", unit: "m", scale: "linear" },
    series: [{ label: "position", unit: "m", y: xs.map((x) => x * 0.123456789) }],
    source: { id: "fixture", commit: null },
  };
}

let root: Root | null = null;

beforeEach(() => {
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
  act(() => {
    root?.unmount();
  });
  root = null;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

function mount(element: ReactNode): HTMLElement {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(element);
  });
  return host;
}

const button = (host: HTMLElement, words: string) => {
  const found = [...host.querySelectorAll("button")].find((b) => b.textContent === words);
  expect(found, `a button "${words}"`).toBeDefined();
  return found as HTMLButtonElement;
};

describe("the data table shows every row, a page at a time", () => {
  it("pages at the set size and says which rows it shows of how many", () => {
    const host = mount(<PlotTable spec={spec(1200)} />);
    expect(PAGE_ROWS).toBe(500);
    expect(host.querySelectorAll("tbody tr")).toHaveLength(500);
    expect(host.textContent).toContain("Rows 1–500 of 1200");
    expect(button(host, "Previous rows").disabled).toBe(true);
  });

  it("reaches every row through its pages, each once, unrounded", () => {
    const rows = 1200;
    const host = mount(<PlotTable spec={spec(rows)} />);
    const seen: string[] = [];
    for (let page = 0; page < 3; page += 1) {
      for (const tr of host.querySelectorAll("tbody tr"))
        seen.push(tr.querySelector("td")?.textContent ?? "");
      if (page < 2)
        act(() => {
          button(host, "Next rows").click();
        });
    }
    expect(seen).toEqual(Array.from({ length: rows }, (_, i) => String(i / 1000)));
    expect(host.textContent).toContain("Rows 1001–1200 of 1200");
    expect(button(host, "Next rows").disabled).toBe(true);
    expect(host.textContent).toContain(String((1199 / 1000) * 0.123456789));
  });

  it("shows a short table whole, with its row count and no page controls", () => {
    const host = mount(<PlotTable spec={spec(3)} />);
    expect(host.querySelectorAll("tbody tr")).toHaveLength(3);
    expect(host.textContent).toContain("Rows 1–3 of 3");
    expect(host.querySelectorAll("button")).toHaveLength(0);
  });
});

describe("the plot draws no value of its own", () => {
  it("turns uPlot's own legend off, so no cursor readout rounds a value", () => {
    expect(plotOptions(spec(3), 640, 320).legend?.show).toBe(false);
  });

  it("draws the chart with no legend element, hidden from assistive tech", () => {
    const host = mount(<Plot spec={spec(3)} />);
    expect(host.querySelector(".u-legend")).toBeNull();
    expect(host.querySelector(".pg-plot-canvas")?.getAttribute("aria-hidden")).toBe("true");
  });
});

/** Three made-up series over the same x, in one unit. */
function three(): PlotSpec {
  const base = spec(4);
  return {
    ...base,
    series: ["first", "second", "third"].map((label, i) => ({
      label,
      unit: "m",
      y: base.xValues.map((x) => x * (i + 1)),
    })),
  };
}

/** The theme as the page reads it: each custom property answers with its own name. */
function stubTheme() {
  vi.spyOn(window, "getComputedStyle").mockReturnValue({
    getPropertyValue: (name: string) => `colour of ${name}`,
  } as never);
}

describe("each series has its own colour, and the legend shows it", () => {
  it("strokes each series in its own colour, in a fixed order", () => {
    stubTheme();
    const strokes = plotOptions(three(), 640, 320)
      .series.slice(1)
      .map((s) => s.stroke);
    expect(strokes).toEqual([
      "colour of --pg-series-1",
      "colour of --pg-series-2",
      "colour of --pg-series-3",
    ]);
    expect(new Set(strokes).size).toBe(3);
  });

  it("gives a legend swatch the very colour its line is drawn in", () => {
    stubTheme();
    const host = mount(<SeriesKey labels={["first", "second", "third"]} />);
    const swatches = [...host.querySelectorAll<HTMLElement>(".pg-plot-swatch")];
    expect(swatches).toHaveLength(3);
    const options = plotOptions(three(), 640, 320);
    swatches.forEach((swatch, i) => {
      expect(swatch.style.borderTopColor).toBe(`var(${seriesColourVar(i)})`);
      expect(options.series[i + 1]?.stroke).toBe(`colour of ${seriesColourVar(i)}`);
    });
    expect([...host.querySelectorAll(".pg-plot-key")].map((k) => k.textContent)).toEqual([
      "first",
      "second",
      "third",
    ]);
  });

  it("keeps a what-if series dashed in the what-if colour, the base in the first colour", () => {
    stubTheme();
    const base = spec(3);
    const options = plotOptions(
      {
        ...base,
        series: [
          { label: "base", unit: "m", y: [0, 1, 2] },
          { label: "changed", unit: "m", y: [0, 1, 3], whatIf: true },
        ],
      },
      640,
      320,
    );
    expect(options.series[1]?.stroke).toBe("colour of --pg-series-1");
    expect(options.series[2]?.stroke).toBe("colour of --color-whatif");
    expect(options.series[2]?.dash).toEqual([6, 4]);
  });

  it("draws no title inside the chart: the frame's heading is its one title", () => {
    expect(plotOptions(three(), 640, 320).title).toBeUndefined();
  });
});

describe("one chart at a time", () => {
  const charts = [
    { key: "a", title: "First chart", thumb: <span>a</span> },
    { key: "b", title: "Second chart", thumb: <span>b</span> },
    { key: "c", title: "Third chart", thumb: <span>c</span> },
  ];

  it("shows the chosen chart alone, and another when its thumbnail is chosen", () => {
    const host = mount(
      <ChartStrip label="Charts of the record" charts={charts}>
        {(key) => <p className="shown">{key}</p>}
      </ChartStrip>,
    );
    const tabs = [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    expect(tabs.map((t) => t.textContent)).toEqual([
      "aFirst chart",
      "bSecond chart",
      "cThird chart",
    ]);
    expect(tabs.map((t) => t.getAttribute("aria-selected"))).toEqual(["true", "false", "false"]);
    expect([...host.querySelectorAll(".shown")].map((p) => p.textContent)).toEqual(["a"]);
    act(() => {
      tabs[2]?.click();
    });
    expect([...host.querySelectorAll(".shown")].map((p) => p.textContent)).toEqual(["c"]);
    expect(host.querySelector('[role="tabpanel"]')?.getAttribute("aria-labelledby")).toBe(
      tabs[2]?.id,
    );
  });

  it("moves between charts with the arrow keys, and wraps at the ends", () => {
    const host = mount(
      <ChartStrip label="Charts" charts={charts}>
        {(key) => <p className="shown">{key}</p>}
      </ChartStrip>,
    );
    const list = host.querySelector('[role="tablist"]');
    act(() => {
      list?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    });
    expect(host.querySelector(".shown")?.textContent).toBe("c");
    act(() => {
      list?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    });
    expect(host.querySelector(".shown")?.textContent).toBe("a");
  });

  it("draws no strip for a single chart", () => {
    const host = mount(
      <ChartStrip label="Charts" charts={charts.slice(0, 1)}>
        {(key) => <p className="shown">{key}</p>}
      </ChartStrip>,
    );
    expect(host.querySelector('[role="tablist"]')).toBeNull();
    expect(host.querySelector(".shown")?.textContent).toBe("a");
  });
});

describe("a thumbnail", () => {
  it("draws every sample of each series, each in its series' colour", () => {
    const host = mount(<Sparkline spec={three()} />);
    const lines = [...host.querySelectorAll("polyline")];
    expect(lines).toHaveLength(3);
    expect(lines.map((l) => l.getAttribute("points")?.trim().split(" ").length)).toEqual([4, 4, 4]);
    expect(lines.map((l) => (l as unknown as HTMLElement).style.stroke)).toEqual([
      "var(--pg-series-1)",
      "var(--pg-series-2)",
      "var(--pg-series-3)",
    ]);
    expect(host.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("draws a flat series across the middle rather than dividing by nothing", () => {
    const flat: PlotSpec = { ...spec(3), series: [{ label: "flat", unit: "m", y: [2, 2, 2] }] };
    const host = mount(<Sparkline spec={flat} />);
    const points = host.querySelector("polyline")?.getAttribute("points") ?? "";
    expect(points).not.toMatch(/NaN|Infinity/);
  });
});

describe("the frame's one-chart layout", () => {
  it("shows the chart alone, with its figures, its summary and every row one click away", () => {
    const host = mount(
      <PlotFrame
        title="Fixture"
        layout="fold"
        legend={<SeriesKey labels={["position"]} />}
        figures={<p className="the-figures">figures</p>}
        summary="Position against time: three samples."
        source={{ id: "fixture", commit: null }}
        plot={<p className="the-plot">plot</p>}
        data={<p className="the-data">data</p>}
      />,
    );
    expect(host.querySelector(".the-plot")).not.toBeNull();
    expect([...host.querySelectorAll("button")].map((b) => b.textContent)).toEqual([]);
    const fold = host.querySelector("details.pg-plot-numbers");
    expect(fold?.hasAttribute("open")).toBe(false);
    expect(fold?.querySelector(".the-data")).not.toBeNull();
    expect(fold?.querySelector(".the-figures")).not.toBeNull();
    expect(fold?.querySelector(".pg-plot-summary")?.textContent).toBe(
      "Position against time: three samples.",
    );
    expect(host.querySelector(".pg-source, [data-source]")).not.toBeNull();
  });

  it("keeps its switch between the plot and its data by default", () => {
    const host = mount(
      <PlotFrame
        title="Fixture"
        summary="A summary."
        source={null}
        plot={<p className="the-plot">plot</p>}
        data={<p className="the-data">data</p>}
      />,
    );
    expect([...host.querySelectorAll("button")].map((b) => b.textContent)).toEqual([
      "Plot",
      "Data",
    ]);
    expect(host.querySelector("details.pg-plot-numbers")).toBeNull();
  });
});
