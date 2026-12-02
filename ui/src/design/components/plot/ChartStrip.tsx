import { type KeyboardEvent, type ReactNode, useId, useState } from "react";

/** One chart the strip offers: its key, its name, and a small picture of it. */
export interface StripChart {
  readonly key: string;
  readonly title: string;
  readonly thumb: ReactNode;
}

/**
 * One chart at a time: a row of thumbnails, each named, as tabs, and beneath them the one chart
 * chosen. The first is chosen at the start; a click or the arrow keys choose another, so the
 * page never grows with the number of charts. A single chart is shown without a strip.
 */
export function ChartStrip({
  label,
  charts,
  children,
}: {
  /** What the strip chooses among, for assistive tech. */
  readonly label: string;
  readonly charts: readonly StripChart[];
  /** The chosen chart, drawn from its key. */
  readonly children: (key: string) => ReactNode;
}) {
  const id = useId();
  const [chosen, setChosen] = useState(0);
  const at = Math.min(chosen, Math.max(0, charts.length - 1));
  const shown = charts[at];
  if (shown === undefined) return null;
  if (charts.length === 1) return <div className="pg-chart-strip">{children(shown.key)}</div>;
  const tabId = (i: number) => `${id}-tab-${String(i)}`;
  const move = (event: KeyboardEvent) => {
    const count = charts.length;
    const next: Readonly<Record<string, number>> = {
      ArrowRight: (at + 1) % count,
      ArrowLeft: (at - 1 + count) % count,
      Home: 0,
      End: count - 1,
    };
    if (!Object.hasOwn(next, event.key)) return;
    const to = next[event.key] ?? at;
    event.preventDefault();
    setChosen(to);
    document.getElementById(tabId(to))?.focus();
  };
  return (
    <div className="pg-chart-strip">
      <div className="pg-chart-thumbs" role="tablist" aria-label={label} onKeyDown={move}>
        {charts.map((chart, i) => (
          <button
            key={chart.key}
            id={tabId(i)}
            type="button"
            role="tab"
            className="pg-chart-thumb"
            aria-selected={i === at}
            aria-controls={`${id}-panel`}
            tabIndex={i === at ? 0 : -1}
            onClick={() => {
              setChosen(i);
            }}
          >
            {chart.thumb}
            <span className="pg-chart-thumb-title">{chart.title}</span>
          </button>
        ))}
      </div>
      <div id={`${id}-panel`} role="tabpanel" aria-labelledby={tabId(at)}>
        {children(shown.key)}
      </div>
    </div>
  );
}
