/**
 * A field of the drawing's record the screen has no name for, drawn as it came: a value with its
 * unit as one quantity, a list as a list, a record as names and values, anything else as written.
 * Nothing is computed, rounded or left out, and nothing in it is drawn as markup.
 */
import type { ReactNode } from "react";

import { Quantity } from "../../design/components/data/Quantity";
import { spaced } from "./words";

const DECIMAL = /^-?(0|[1-9][0-9]*)(\.[0-9]+)?$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isFigure(value: unknown): value is number | string {
  return (
    (typeof value === "number" && Number.isFinite(value)) ||
    (typeof value === "string" && DECIMAL.test(value))
  );
}

/** A value with its unit and nothing else: ``{value, unit}``, the value a figure or figures. */
function quantityOf(value: Record<string, unknown>): ReactNode {
  const keys = Object.keys(value);
  if (keys.length !== 2 || typeof value.unit !== "string" || value.unit.trim() === "") return null;
  const { unit } = value;
  const figures: unknown = value.value;
  if (isFigure(figures)) return <Quantity value={figures} unit={unit} />;
  if (Array.isArray(figures) && figures.length > 0) {
    const all = (figures as unknown[]).filter(isFigure);
    if (all.length !== figures.length) return null;
    return (
      <span className="pg-drawing-figures">
        {all.map((figure, i) => (
          // A position's figures have no identity but their place.
          <Quantity key={i} value={figure} unit={unit} />
        ))}
      </span>
    );
  }
  return null;
}

export function Later({ value }: { readonly value: unknown }): ReactNode {
  if (value === null || value === undefined) return <span className="pg-muted">none</span>;
  if (typeof value === "string") return <span className="pg-drawing-word">{value}</span>;
  if (typeof value === "number" || typeof value === "boolean")
    return <span className="pg-drawing-word">{String(value)}</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="pg-muted">none</span>;
    return (
      <ol className="pg-drawing-later-list">
        {(value as unknown[]).map((entry, i) => (
          // A record's list has no identity but its order.
          <li key={i}>
            <Later value={entry} />
          </li>
        ))}
      </ol>
    );
  }
  if (!isRecord(value)) return null;
  const quantity = quantityOf(value);
  if (quantity !== null) return quantity;
  return (
    <dl className="pg-drawing-facts">
      {Object.entries(value).map(([name, entry]) => (
        <div key={name} className="pg-drawing-fact">
          <dt>{spaced(name)}</dt>
          <dd>
            <Later value={entry} />
          </dd>
        </div>
      ))}
    </dl>
  );
}
