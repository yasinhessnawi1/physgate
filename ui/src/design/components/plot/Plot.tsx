import "uplot/dist/uPlot.min.css";
import "./plot.css";

import { useEffect, useRef, useState } from "react";
import uPlot from "uplot";

import { unitLabel, valueLabel } from "../../quantity";
import { Button } from "../actions/Button";
import type { Source } from "../data/source";

/** An axis: what it measures and its unit. There is no unitless axis. */
export interface Axis {
  readonly label: string;
  readonly unit: string;
  readonly scale: "linear" | "log";
}

/** One series of points, in the y axis's unit. A what-if series is drawn dashed. */
export interface Series {
  readonly label: string;
  readonly unit: string;
  readonly y: readonly number[];
  readonly whatIf?: boolean;
}

/**
 * A time-series or frequency plot (a step response, one half of a Bode plot). Every series
 * shares the x values and must be in the y axis's unit: a mismatch is refused, never converted.
 */
export interface PlotSpec {
  readonly title: string;
  readonly x: Axis;
  readonly xValues: readonly number[];
  readonly y: Axis;
  readonly series: readonly Series[];
  readonly source: Source;
}

export class PlotSpecError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PlotSpecError";
  }
}

/** The label an axis is drawn with: what it measures and its unit, always both. */
export function axisLabel(axis: Axis): string {
  return `${axis.label} [${unitLabel(axis.unit)}]`;
}

/** ``spec`` if it is drawable as specified; otherwise refuse it with the reason. */
export function checkPlot(spec: PlotSpec): PlotSpec {
  for (const axis of [spec.x, spec.y]) {
    if (axis.unit.trim() === "") throw new PlotSpecError(`the axis "${axis.label}" has no unit`);
  }
  if (spec.series.length === 0) throw new PlotSpecError("a plot with no series shows nothing");
  for (const series of spec.series) {
    if (series.unit !== spec.y.unit) {
      throw new PlotSpecError(
        `the series "${series.label}" is in ${series.unit}, its axis in ${spec.y.unit}; nothing is converted`,
      );
    }
    if (series.y.length !== spec.xValues.length) {
      throw new PlotSpecError(`the series "${series.label}" does not have one value per x`);
    }
  }
  const all = [...spec.xValues, ...spec.series.flatMap((s) => s.y)];
  if (!all.every(Number.isFinite))
    throw new PlotSpecError("a plotted value is not a finite number");
  if (spec.x.scale === "log" && !spec.xValues.every((v) => v > 0)) {
    throw new PlotSpecError("a log axis cannot hold zero or a negative value");
  }
  if (spec.y.scale === "log" && !spec.series.every((s) => s.y.every((v) => v > 0))) {
    throw new PlotSpecError("a log axis cannot hold zero or a negative value");
  }
  return spec;
}

/** How many colours the series palette holds: as many as one plot may hold traces. */
export const SERIES_SLOTS = 6;

/**
 * The custom property the series at ``index`` is drawn in: one colour per series, in a fixed
 * order, the same for its line and its legend swatch. The palette's values are theme tokens.
 */
export function seriesColourVar(index: number): string {
  return `--pg-series-${String((index % SERIES_SLOTS) + 1)}`;
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function token(name: string): string {
  return cssVar(`--color-${name}`);
}

/**
 * uPlot's options for a checked spec. Colours come from the theme's tokens: each recorded series
 * its own, in order; a what-if series the what-if colour, dashed. The chart draws no title of
 * its own, since the frame around it carries the one heading.
 */
export function plotOptions(spec: PlotSpec, width: number, height: number): uPlot.Options {
  // uPlot's scale distribution: 1 linear, 3 logarithmic. Its enum is an ambient const enum,
  // which isolated modules cannot read, so its two documented values are written here.
  const distribution = (axis: Axis) =>
    // eslint-disable-next-line @typescript-eslint/no-unsafe-enum-assignment -- see above
    (axis.scale === "log" ? 3 : 1) as uPlot.Scale.Distr;
  return {
    width,
    height,
    // uPlot's own legend shows the value under the cursor in fewer digits than recorded; the
    // frame's legend names each series instead, and the table holds every value as recorded.
    legend: { show: false },
    scales: {
      x: { time: false, distr: distribution(spec.x) },
      y: { distr: distribution(spec.y) },
    },
    axes: [
      { label: axisLabel(spec.x), stroke: token("text-2"), grid: { stroke: token("border") } },
      { label: axisLabel(spec.y), stroke: token("text-2"), grid: { stroke: token("border") } },
    ],
    series: [
      { label: axisLabel(spec.x) },
      ...spec.series.map((s, i) => ({
        label: `${s.label} [${unitLabel(s.unit)}]`,
        stroke: s.whatIf === true ? token("whatif") : cssVar(seriesColourVar(i)),
        width: 2,
        ...(s.whatIf === true ? { dash: [6, 4] } : {}),
      })),
    ],
  };
}

/**
 * The plot, with a text summary and a table of the same values beneath it: a picture alone is
 * not readable by everyone, and the table is the record the picture was drawn from.
 */
/**
 * A checked plot: the chart drawn by uPlot (hidden from assistive tech, which reads the table),
 * and the same points as a table. The frame around it carries the summary and the source.
 */
export function Plot({
  spec,
  height = 320,
}: {
  readonly spec: PlotSpec;
  /** The chart's height in pixels; its width is its holder's. */
  readonly height?: number;
}) {
  const checked = checkPlot(spec);
  const holder = useRef<HTMLDivElement>(null);
  // The colours are read from the theme when the chart is drawn, so a change of theme redraws it.
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme ?? "");
  useEffect(() => {
    const watch = new MutationObserver(() => {
      setTheme(document.documentElement.dataset.theme ?? "");
    });
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      watch.disconnect();
    };
  }, []);
  useEffect(() => {
    const node = holder.current;
    if (node === null) return;
    const data: uPlot.AlignedData = [
      Float64Array.from(checked.xValues),
      ...checked.series.map((s) => Float64Array.from(s.y)),
    ];
    const chart = new uPlot(plotOptions(checked, node.clientWidth || 640, height), data, node);
    return () => {
      chart.destroy();
    };
  }, [checked, height, theme]);
  return <div ref={holder} className="pg-plot-canvas" aria-hidden="true" />;
}

/** How many rows the data table shows at once; every row stays reachable, page by page. */
export const PAGE_ROWS = 500;

/**
 * The plot's points as a table: every x and every series value, as recorded, in pages of
 * ``PAGE_ROWS`` rows. Paging never thins, skips or rounds a row.
 */
export function PlotTable({ spec }: { readonly spec: PlotSpec }) {
  const checked = checkPlot(spec);
  const [page, setPage] = useState(0);
  const rows = checked.xValues.length;
  const pages = Math.max(1, Math.ceil(rows / PAGE_ROWS));
  const shown = Math.min(page, pages - 1);
  const from = shown * PAGE_ROWS;
  const to = Math.min(rows, from + PAGE_ROWS);
  const label = `${checked.title}: the data`;
  return (
    <div className="pg-plot-data">
      <div className="pg-plot-pager" role="group" aria-label={`${label}, by page`}>
        {pages > 1 && (
          <Button
            size="sm"
            disabled={shown === 0}
            onClick={() => {
              setPage(shown - 1);
            }}
          >
            Previous rows
          </Button>
        )}
        <span className="pg-plot-rows" aria-live="polite">
          Rows {rows === 0 ? 0 : from + 1}–{to} of {rows}
        </span>
        {pages > 1 && (
          <Button
            size="sm"
            disabled={shown === pages - 1}
            onClick={() => {
              setPage(shown + 1);
            }}
          >
            Next rows
          </Button>
        )}
      </div>
      <table className="pg-table pg-plot-table" aria-label={label}>
        <thead>
          <tr>
            <th scope="col">{axisLabel(checked.x)}</th>
            {checked.series.map((s) => (
              <th key={s.label} scope="col">
                {s.label} [{unitLabel(s.unit)}]
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {checked.xValues.slice(from, to).map((x, i) => (
            <tr key={String(from + i)}>
              <td className="pg-num">{valueLabel(x)}</td>
              {checked.series.map((s) => (
                <td key={s.label} className="pg-num">
                  {valueLabel(s.y[from + i] ?? Number.NaN)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
