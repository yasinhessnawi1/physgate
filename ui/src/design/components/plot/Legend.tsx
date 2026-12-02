import { seriesColourVar } from "./Plot";

/**
 * A plot's legend: each series' label beside a swatch in the very colour its line is drawn in,
 * in the series' order. The label is text in the text's ink; the swatch carries the identity.
 */
export function SeriesKey({ labels }: { readonly labels: readonly string[] }) {
  return (
    <>
      {labels.map((label, i) => (
        <span key={`${String(i)}:${label}`} className="pg-plot-key" data-series={i + 1}>
          <span
            className="pg-plot-swatch"
            style={{ borderTopColor: `var(${seriesColourVar(i)})` }}
            aria-hidden="true"
          />
          {label}
        </span>
      ))}
    </>
  );
}
