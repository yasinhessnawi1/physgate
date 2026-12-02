import { type ReactNode, useState } from "react";

import { Segmented } from "../actions/Segmented";
import type { Source } from "../data/source";
import { SourceChip } from "../data/SourceChip";

/**
 * The one frame for every plot: its title, legend, a text summary of what it shows (required),
 * the plot's data as a table, and its source. A frame holding a what-if series is dashed in the
 * what-if colour.
 *
 * Two layouts. By default a switch shows the plot or its data, and the summary stands under it.
 * In the ``fold`` layout the chart stands alone, with what is given as ``figures`` beneath it,
 * and the summary and every row are one click away in a closed fold, so the page height does not
 * grow with the data.
 */
export function PlotFrame({
  title,
  subtitle,
  legend,
  summary,
  source,
  plot,
  data,
  whatIf = false,
  layout = "switch",
  figures,
  numbersLabel = "Numbers",
}: {
  readonly title: string;
  readonly subtitle?: string;
  readonly legend?: ReactNode;
  /** What the plot shows, in words: read by everyone, and all a screen reader gets of the chart. */
  readonly summary: string;
  readonly source: Source | null;
  readonly plot: ReactNode;
  /** The same points as a table. */
  readonly data: ReactNode;
  readonly whatIf?: boolean;
  readonly layout?: "switch" | "fold";
  /** Shown under the chart in the fold layout: the chart's figures as the record states them. */
  readonly figures?: ReactNode;
  /** The fold's words in the fold layout. */
  readonly numbersLabel?: string;
}) {
  const [view, setView] = useState<"plot" | "data">("plot");
  if (summary.trim() === "") throw new Error("a plot carries a text summary of what it shows");
  const folded = layout === "fold";
  const shown = folded ? "plot" : view;
  return (
    <figure
      className={whatIf ? "pg-plot pg-plot-whatif" : "pg-plot"}
      {...(source === null
        ? {}
        : { "data-source": `${source.id}@${source.commit ?? "no commit"}` })}
    >
      <div className="pg-plot-head">
        <div>
          <h3 className="pg-plot-title">{title}</h3>
          {subtitle !== undefined && <div className="pg-plot-sub">{subtitle}</div>}
        </div>
        {!folded && (
          <Segmented
            label={`${title}: plot or data`}
            value={view}
            onChange={setView}
            options={[
              { value: "plot", label: "Plot" },
              { value: "data", label: "Data" },
            ]}
          />
        )}
      </div>
      {legend !== undefined && <div className="pg-plot-legend">{legend}</div>}
      {/* A region the keyboard can reach, since a wide plot or table scrolls inside it. */}
      <div className="pg-plot-area" role="region" aria-label={`${title}: ${shown}`} tabIndex={0}>
        {shown === "plot" ? plot : data}
      </div>
      {folded && figures}
      <figcaption className="pg-plot-foot">
        {folded ? (
          <details className="pg-details pg-plot-numbers">
            <summary>{numbersLabel}</summary>
            <p className="pg-plot-summary">{summary}</p>
            {data}
          </details>
        ) : (
          <p className="pg-plot-summary">{summary}</p>
        )}
        <SourceChip id={source?.id ?? null} commit={source?.commit ?? null} />
      </figcaption>
    </figure>
  );
}
