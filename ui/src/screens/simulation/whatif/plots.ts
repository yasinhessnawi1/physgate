/**
 * The plots of one what-if: one per trace, each holding two series over the same x, the base and
 * the what-if. Nothing is computed over the samples: the columns are drawn as the server sent
 * them, and the summary names only how many there are and the span they cover.
 */
import type { WhatIfRun } from "../../../api/whatif";
import type { Source } from "../../../design/components/data/source";
import type { PlotSpec } from "../../../design/components/plot/Plot";
import { traceLabel } from "../../../words/series";
import { baseSeries, changedSeries, plotSubtitle, plotSummary } from "../../../words/whatif";

/** One plot, ready for its frame. */
export interface WhatIfPlot {
  readonly key: string;
  readonly title: string;
  readonly subtitle: string;
  readonly summary: string;
  readonly spec: PlotSpec;
}

/** Where a what-if's figures come from: the run's export, at the commit its law was read at. */
export function exportSource(runId: string, lawCommit: string): Source {
  return { id: `whole-design export of run ${runId}`, commit: lawCommit };
}

/** A what-if's plots, in the order its traces were sent: the base first, the what-if dashed. */
export function plotsOf(run: WhatIfRun, source: Source): WhatIfPlot[] {
  return run.traces.flatMap((trace, i) => {
    const base = run.base[i];
    if (base === undefined) return [];
    const title = traceLabel(trace.name);
    return [
      {
        key: trace.name,
        title,
        subtitle: plotSubtitle(title, run.x.name),
        summary: plotSummary(title, run.x),
        spec: {
          title,
          x: { label: traceLabel(run.x.name), unit: run.x.unit, scale: "linear" as const },
          xValues: run.x.values,
          y: { label: title, unit: trace.unit, scale: "linear" as const },
          series: [
            { label: baseSeries(title), unit: base.unit, y: base.values },
            { label: changedSeries(title), unit: trace.unit, y: trace.values, whatIf: true },
          ],
          source,
        },
      },
    ];
  });
}
