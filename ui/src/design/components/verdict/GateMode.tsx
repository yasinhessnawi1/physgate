import type { CSSProperties } from "react";

import { Icon, type IconName } from "../icons/Icon";
import type { Verdict } from "./verdict";
import { VerdictBadge } from "./VerdictBadge";

/** The gate mode a run was recorded under. */
export type GateMode = "on" | "observe" | "off";

const MODES: Readonly<Record<GateMode, readonly [IconName, string]>> = {
  on: ["shield-check", "Gate on"],
  observe: ["eye", "Observe · not gated"],
  off: ["shield-off", "Gate off"],
};

/** What the normal mode means, on hover. */
const ON_TIP = "Gate on: the physics gate checked each design before a reviewer read it.";

/** A badge in its normal state: a grey icon, no box. */
const QUIET: CSSProperties = {
  color: "var(--color-text-2)",
  background: "transparent",
  borderColor: "transparent",
  padding: 0,
};

/**
 * On, the normal mode, is quiet by default: a grey shield, its words on hover and in its
 * accessible name (``quiet={false}`` draws the solid-ink badge with its words, for a place where
 * the badge is the only value). Observe is purple, hatched and says it is not gated; off is grey
 * and says so: an unusual mode always shows its words.
 */
export function GateModeBadge({
  mode,
  quiet = true,
}: {
  readonly mode: GateMode;
  /** Draw the normal mode as a quiet icon. Default true. */
  readonly quiet?: boolean;
}) {
  const [icon, word] = MODES[mode];
  if (mode === "on" && quiet) {
    return (
      <span
        className="pg-badge pg-gate pg-gate-on pg-badge-quiet"
        title={ON_TIP}
        style={QUIET}
        data-quiet=""
      >
        <Icon name={icon} size={14} />
        <span className="pg-visually-hidden">{word}</span>
      </span>
    );
  }
  return (
    <span className={`pg-badge pg-gate pg-gate-${mode}`}>
      <Icon name={icon} size={11} />
      {word}
    </span>
  );
}

const WOULD: Readonly<Record<"pass" | "fail" | "warn", string>> = {
  pass: "Would pass",
  fail: "Would fail",
  warn: "Would warn",
};

/**
 * A gate check's outcome under the mode it ran in. Under observe nothing was enforced, so a
 * result there is never a filled pass or fail: it reads "Would fail · not enforced" in a dashed,
 * hatched outline. An unchecked outcome is unchecked in every mode.
 */
export function GateOutcome({
  mode,
  outcome,
}: {
  readonly mode: GateMode;
  readonly outcome: Verdict;
}) {
  if (mode === "observe" && outcome !== "unchecked") {
    return (
      <span className={`pg-badge pg-observed pg-observed-${outcome}`}>
        {WOULD[outcome]} · not enforced
      </span>
    );
  }
  return <VerdictBadge verdict={outcome} />;
}
