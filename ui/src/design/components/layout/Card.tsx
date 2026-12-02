import type { ReactNode } from "react";

/**
 * How a card or a figure stands, in three weights: normal is quiet (grey or none), attention is
 * amber, wrong is red. ``pass`` is green and ``live`` is the colour of a run going.
 */
export type Tone = "pass" | "warn" | "fail" | "live" | "quiet";

/** The word a tone's colour stands for, read by a screen reader and shown on hover. */
export const TONE_WORDS: Readonly<Record<Tone, string>> = {
  pass: "fine",
  warn: "needs attention",
  fail: "wrong",
  live: "going",
  quiet: "nothing to report",
};

/** A small coloured dot with its word on hover and for a screen reader. */
export function ToneDot({ tone, word }: { readonly tone: Tone; readonly word?: string }) {
  const said = word ?? TONE_WORDS[tone];
  return (
    <span className={`pg-dot pg-dot-${tone}`} title={said}>
      <span className="pg-visually-hidden">{said}</span>
    </span>
  );
}

/**
 * A card: a title with an optional status dot, at most one line under it, the body, and a footer
 * for what is opened on demand (a "Technical details" fold). The title carries the weight; the
 * contents are read after it.
 */
export function Card({
  title,
  tone,
  toneWord,
  lead,
  aside,
  footer,
  label,
  className,
  children,
}: {
  readonly title: ReactNode;
  readonly tone?: Tone;
  /** The word for the tone's dot, when the default word is not the right one. */
  readonly toneWord?: string;
  /** One line under the title, no more. */
  readonly lead?: ReactNode;
  /** Beside the title, at its right: a link or a button. */
  readonly aside?: ReactNode;
  /** Last in the card: a fold, closed by default. */
  readonly footer?: ReactNode;
  /** The card's accessible name, when the title is not plain text. */
  readonly label?: string;
  readonly className?: string;
  readonly children?: ReactNode;
}) {
  return (
    <section
      className={className === undefined ? "pg-card pg-ucard" : `pg-card pg-ucard ${className}`}
      aria-label={label ?? (typeof title === "string" ? title : undefined)}
    >
      <header className="pg-ucard-head">
        <h2 className="pg-ucard-title">
          {tone !== undefined && (
            <ToneDot tone={tone} {...(toneWord === undefined ? {} : { word: toneWord })} />
          )}
          {title}
        </h2>
        {aside !== undefined && <div className="pg-ucard-aside">{aside}</div>}
      </header>
      {lead !== undefined && <p className="pg-ucard-lead">{lead}</p>}
      {children}
      {footer !== undefined && <footer className="pg-ucard-foot">{footer}</footer>}
    </section>
  );
}
