/**
 * One key result: the whole design's simulation, one line against time, read from the record the
 * completing area sealed. The chart is drawn from the record's own samples; the Simulation screen
 * holds every record, every trace and the data.
 */
import { attemptRecords, attemptRoute, recordRoute, recordSamples } from "../../api/series";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import { quantityLabel } from "../../words/humanise";
import { recordAddress } from "../common/addresses";
import { useJson } from "../common/read";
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
): { readonly points: string; readonly zeroY: number | null } {
  const n = Math.min(xs.length, ys.length);
  if (n < 2) return { points: "", zeroY: null };
  const x0 = xs[0] ?? 0;
  const x1 = xs[n - 1] ?? 1;
  let lo = Infinity;
  let hi = -Infinity;
  for (let i = 0; i < n; i += 1) {
    const y = ys[i] ?? 0;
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
  return { points: out.join(" "), zeroY: lo <= 0 && hi >= 0 ? py(0) : null };
}

/** A number to three significant figures, as a person reads it. */
export function threeFigures(value: number): string {
  if (value === 0) return "0";
  return Number(value.toPrecision(3)).toString();
}

/** An angle in radians with its degrees beside it. */
export function withDegrees(value: number, unit: string): string {
  const shown = `${threeFigures(value)} ${unit}`;
  return unit === "rad" ? `${shown} (${threeFigures((value * 180) / Math.PI)}°)` : shown;
}

function Chart({
  base,
  runKey,
  at,
  record,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly at: KeyAttempt;
  readonly record: string;
}) {
  const samples = useJson(recordRoute(base, at.subtask, at.attempt, record), recordSamples);
  if (samples.result === null) return <LoadingState reading="the simulation" rows={2} />;
  if (!samples.result.ok)
    return (
      <ErrorState
        title="The simulation could not be read"
        {...samples.result.refusal}
        route={samples.route}
        onRetry={samples.again}
      />
    );
  const { x, traces } = samples.result.value;
  const trace = keyTrace(traces);
  if (trace === null) return <p className="pg-panel-empty">{OVERVIEW_COPY.noResult}</p>;
  const { points, zeroY } = linePoints(x.values, trace.values);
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
          {name} <span className="pg-muted">[{trace.unit}]</span> against time{" "}
          <span className="pg-muted">[{x.unit}]</span>
        </span>
        <span className="pg-keyresult-figures">
          <span>
            Largest <strong className="mono">{withDegrees(peak, trace.unit)}</strong>
          </span>
          <span>
            Last <strong className="mono">{withDegrees(final, trace.unit)}</strong>
          </span>
          <span>
            Over{" "}
            <strong className="mono">
              {threeFigures((x.values.at(-1) ?? 0) - (x.values[0] ?? 0))} {x.unit}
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
        <polyline className="pg-keyresult-line" points={points} />
      </svg>
    </a>
  );
}

export function KeyResult({
  base,
  runKey,
  at,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly at: KeyAttempt;
}) {
  const records = useJson(attemptRoute(base, at.subtask, at.attempt), attemptRecords);
  if (records.result === null) return <LoadingState reading="the simulations" rows={2} />;
  if (!records.result.ok)
    return (
      <ErrorState
        title="The simulations could not be read"
        {...records.result.refusal}
        route={records.route}
        onRetry={records.again}
      />
    );
  const record = keyRecord(records.result.value);
  if (record === null) return <p className="pg-panel-empty">{OVERVIEW_COPY.noResult}</p>;
  return <Chart base={base} runKey={runKey} at={at} record={record} />;
}
