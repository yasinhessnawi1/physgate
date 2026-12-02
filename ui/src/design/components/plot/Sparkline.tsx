import { checkPlot, type PlotSpec, seriesColourVar } from "./Plot";

/** The drawing box a thumbnail is laid out in; the picture is stretched to its holder. */
const WIDTH = 100;
const HEIGHT = 40;

function scaled(value: number, log: boolean): number {
  return log ? Math.log10(value) : value;
}

/** The lowest and highest of ``values``, by one pass (a long record overflows a spread). */
function extent(values: Iterable<number>): readonly [number, number] {
  let low = Number.POSITIVE_INFINITY;
  let high = Number.NEGATIVE_INFINITY;
  for (const v of values) {
    if (v < low) low = v;
    if (v > high) high = v;
  }
  return [low, high];
}

/** Where ``value`` lies between ``low`` and ``high``, from 0 to 1; the middle for a flat span. */
function place(value: number, [low, high]: readonly [number, number]): number {
  return high > low ? (value - low) / (high - low) : 0.5;
}

/**
 * A thumbnail of a checked plot: every sample of every series as a line in its series' colour,
 * scaled to the box as the chart scales to its axes. It is a picture of the chart beside it, so
 * it is hidden from assistive tech: the chart's name is the words beside it.
 */
export function Sparkline({ spec }: { readonly spec: PlotSpec }) {
  const checked = checkPlot(spec);
  const xLog = checked.x.scale === "log";
  const yLog = checked.y.scale === "log";
  const xs = checked.xValues.map((x) => scaled(x, xLog));
  const xSpan = extent(xs);
  const ySpan = extent(checked.series.flatMap((s) => s.y.map((y) => scaled(y, yLog))));
  return (
    <svg
      className="pg-sparkline"
      viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      {checked.series.map((series, i) => (
        <polyline
          key={`${String(i)}:${series.label}`}
          points={series.y
            .map((y, j) => {
              const px = place(xs[j] ?? 0, xSpan) * WIDTH;
              const py = (1 - place(scaled(y, yLog), ySpan)) * HEIGHT;
              return `${String(px)},${String(py)}`;
            })
            .join(" ")}
          style={
            series.whatIf === true
              ? { stroke: "var(--color-whatif)", strokeDasharray: "4 3" }
              : { stroke: `var(${seriesColourVar(i)})` }
          }
        />
      ))}
    </svg>
  );
}
