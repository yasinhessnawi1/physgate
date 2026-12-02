import type { ReactNode } from "react";

import { WholeIds } from "./Id";

/** One row of a fold: what the value is, in words, and the value (often an ``Id``). */
export type TechnicalRow = readonly [label: string, value: ReactNode];

/**
 * The fold where ids and fingerprints live: closed by default, placed last in a card or a
 * section, and opened only by a reader who wants them. Its rows are a two-column list; any other
 * content goes in as children, after the rows. Every ``Id`` inside it is shown whole, with no
 * second toggle.
 */
export function TechnicalDetails({
  rows = [],
  children,
  summary = "Technical details (ids and fingerprints)",
}: {
  readonly rows?: readonly TechnicalRow[];
  readonly children?: ReactNode;
  /** The fold's title, when it holds something more particular than ids and fingerprints. */
  readonly summary?: string;
}) {
  return (
    <details className="pg-details pg-technical">
      <summary>{summary}</summary>
      <WholeIds.Provider value={true}>
        {rows.length > 0 && (
          <dl className="pg-state-context">
            {rows.map(([label, value], i) => (
              <div className="pg-state-context-row" key={`${String(i)} ${label}`}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        )}
        {children}
      </WholeIds.Provider>
    </details>
  );
}
