/**
 * One key result: the whole design's simulation, one line against time, read from the record the
 * completing area sealed. The chart is drawn from the record's own samples; the Simulation screen
 * holds every record, every trace and the data.
 */
import { type AttemptRecords, recordRoute, recordSamples } from "../../api/series";
import { unitLabel } from "../../design/quantity";
import { LoadingState } from "../../design/components/status/States";
import { quantityLabel } from "../../words/humanise";
import { recordAddress } from "../common/addresses";
import { useJson } from "../common/read";
import { Unread } from "./Unread";
import { type KeyAttempt, keyRecord, keyTrace } from "./glance";
import { OVERVIEW_COPY } from "./words";

const W = 640;
const H = 180;
const PAD_L = 8;
const PAD_R = 8;
const PAD_T = 10;
const PAD_B = 10;
/** At most this many columns of the chart, each drawn by its lowest and highest sample. */
const COLUMNS = 320;

/**
 * The line's points in the chart's box: each column of samples kept as its lowest and highest
 * value, in the order they came, so a peak is never lost to thinning.
 */
export function linePoints(
  xs: readonly number[],
  ys: readonly number[],
  width = W,
  height = H,
  /** Values the chart's range must hold as well, such as a limit drawn across it. */
  also: readonly number[] = [],
): {
  readonly points: string;
  readonly zeroY: number | null;
  /** Where each of ``also`` is drawn, in the chart's box. */
  readonly alsoY: readonly number[];
} {
  const n = Math.min(xs.length, ys.length);
  if (n < 2) return { points: "", zeroY: null, alsoY: [] };
  const x0 = xs[0] ?? 0;
  const x1 = xs[n - 1] ?? 1;
  let lo = Infinity;
  let hi = -Infinity;
  for (const y of [...ys.slice(0, n), ...also]) {
    if (y < lo) lo = y;
    if (y > hi) hi = y;
  }
  const span = hi - lo === 0 ? 1 : hi - lo;
  const px = (x: number) => PAD_L + ((x - x0) / (x1 - x0 || 1)) * (width - PAD_L - PAD_R);
  const py = (y: number) => PAD_T + (1 - (y - lo) / span) * (height - PAD_T - PAD_B);
  const per = Math.max(1, Math.ceil(n / COLUMNS));
  const out: string[] = [];
  for (let start = 0; start < n; start += per) {
    const end = Math.min(n, start + per);
    let iMin = start;
    let iMax = start;
    for (let i = start; i < end; i += 1) {
      if ((ys[i] ?? 0) < (ys[iMin] ?? 0)) iMin = i;
      if ((ys[i] ?? 0) > (ys[iMax] ?? 0)) iMax = i;
    }
    for (const i of iMin <= iMax ? [iMin, iMax] : [iMax, iMin])
      out.push(`${px(xs[i] ?? 0).toFixed(1)},${py(ys[i] ?? 0).toFixed(1)}`);
  }
  return {
    points: out.join(" "),
    zeroY: lo <= 0 && hi >= 0 ? py(0) : null,
    alsoY: also.map(py),
  };
}

/** A number to three significant figures, as a person reads it. */
export function threeFigures(value: number): string {
  if (value === 0) return "0";
  return Number(value.toPrecision(3)).toString();
}

/** An angle in radians with its degrees beside it. */
export function withDegrees(value: number, unit: string): string {
  const shown = `${threeFigures(value)} ${unitLabel(unit)}`;
  return unit === "rad" ? `${shown} (${threeFigures((value * 180) / Math.PI)}°)` : shown;
}

function Chart({
  base,
  runKey,
  at,
  record,
  stop,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly at: KeyAttempt;
  readonly record: string;
  /** The stop angle, drawn both ways across a tilt in rad; ``null`` when none is recorded. */
  readonly stop: number | null;
}) {
  const samples = useJson(recordRoute(base, at.subtask, at.attempt, record), recordSamples);
  if (samples.result === null) return <LoadingState reading="the simulation" rows={2} />;
  if (!samples.result.ok)
    return <Unread title="The simulation could not be read" refusal={samples.result.refusal} />;
  const { x, traces } = samples.result.value;
  const trace = keyTrace(traces);
  if (trace === null) return <p className="pg-panel-empty">{OVERVIEW_COPY.noResult}</p>;
  const limits = stop !== null && trace.unit === "rad" ? [stop, -stop] : [];
  const { points, zeroY, alsoY } = linePoints(x.values, trace.values, W, H, limits);
  const peak = trace.values.reduce((m, v) => (Math.abs(v) > Math.abs(m) ? v : m), 0);
  const final = trace.values.at(-1) ?? 0;
  const name = quantityLabel(trace.name);
  return (
    <a
      className="pg-keyresult"
      href={recordAddress(runKey, at.subtask, at.attempt, record)}
      aria-label={`${name} against time: largest ${withDegrees(peak, trace.unit)}, last ${withDegrees(final, trace.unit)}. Open it in Simulation.`}
    >
      <div className="pg-keyresult-head">
        <span className="pg-keyresult-name">
          {name} <span className="pg-muted">[{unitLabel(trace.unit)}]</span> against time{" "}
          <span className="pg-muted">[{unitLabel(x.unit)}]</span>
        </span>
        <span className="pg-keyresult-figures">
          <span>
            Largest <strong className="mono">{withDegrees(peak, trace.unit)}</strong>
          </span>
          <span>
            Last <strong className="mono">{withDegrees(final, trace.unit)}</strong>
          </span>
          {limits.length > 0 && stop !== null && (
            <span className="pg-keyresult-stop">
              Stop angle <strong className="mono">{withDegrees(stop, "rad")}</strong>
            </span>
          )}
          <span>
            Over{" "}
            <strong className="mono">
              {threeFigures((x.values.at(-1) ?? 0) - (x.values[0] ?? 0))} {unitLabel(x.unit)}
            </strong>
          </span>
        </span>
      </div>
      <svg
        className="pg-keyresult-chart"
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {zeroY !== null && (
          <line className="pg-keyresult-zero" x1={PAD_L} x2={W - PAD_R} y1={zeroY} y2={zeroY} />
        )}
        {alsoY.map((y, i) => (
          <line
            key={String(i)}
            className="pg-keyresult-limit"
            x1={PAD_L}
            x2={W - PAD_R}
            y1={y}
            y2={y}
          />
        ))}
        <polyline className="pg-keyresult-line" points={points} />
      </svg>
    </a>
  );
}

/** The key result from the attempt's records, already read with the whole robot's check. */
export function KeyResult({
  base,
  runKey,
  at,
  records,
  stop,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly at: KeyAttempt;
  readonly records: AttemptRecords;
  readonly stop: number | null;
}) {
  const record = keyRecord(records);
  if (record === null) return <p className="pg-panel-empty">{OVERVIEW_COPY.noResult}</p>;
  return <Chart base={base} runKey={runKey} at={at} record={record} stop={stop} />;
}
