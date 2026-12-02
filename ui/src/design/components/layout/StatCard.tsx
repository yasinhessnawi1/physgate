import type { ReactNode } from "react";

import { Icon, type IconName } from "../icons/Icon";
import { type Tone, TONE_WORDS } from "./Card";

/** The points of a small line drawn in a 100 by 24 box, from ``values`` as given. */
export function sparkPoints(values: readonly number[]): string {
  if (values.length < 2) return "";
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = high - low;
  return values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * 100;
      const y = span === 0 ? 12 : 22 - ((v - low) / span) * 20;
      return `${x.toFixed(2)},${y.toFixed(2)}`;
    })
    .join(" ");
}

/**
 * One headline figure: an icon, the figure large, a label of a few words under it, and an
 * optional colour bar on its left edge for how it stands. With ``href`` the whole card is a link
 * to where the figure comes from. The figure is given as the screen formats it; nothing is
 * rounded here.
 */
export function StatCard({
  icon,
  figure,
  label,
  tone,
  toneWord,
  href,
  title,
  spark,
}: {
  readonly icon?: IconName;
  readonly figure: ReactNode;
  /** A few words: what the figure counts. */
  readonly label: string;
  readonly tone?: Tone;
  readonly toneWord?: string;
  readonly href?: string;
  /** Said on hover: where the figure is read from, or what it leaves out. */
  readonly title?: string;
  /** A small line under the figure, as recorded. */
  readonly spark?: readonly number[];
}) {
  const said = tone === undefined ? undefined : (toneWord ?? TONE_WORDS[tone]);
  const body = (
    <>
      {icon !== undefined && (
        <span className="pg-stat-icon" aria-hidden="true">
          <Icon name={icon} size={18} />
        </span>
      )}
      <span className="pg-stat-figure">{figure}</span>
      <span className="pg-stat-label">{label}</span>
      {said !== undefined && <span className="pg-visually-hidden"> ({said})</span>}
      {spark !== undefined && spark.length > 1 && (
        <svg
          className="pg-stat-spark"
          viewBox="0 0 100 24"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <polyline points={sparkPoints(spark)} />
        </svg>
      )}
    </>
  );
  const className = tone === undefined ? "pg-stat" : `pg-stat pg-stat-${tone}`;
  return href === undefined ? (
    <div className={className} title={title}>
      {body}
    </div>
  ) : (
    <a className={`${className} pg-stat-link`} href={href} title={title}>
      {body}
    </a>
  );
}
