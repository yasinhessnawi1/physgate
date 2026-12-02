import type { CSSProperties } from "react";

import { Icon } from "../icons/Icon";

/** Whether a run's role sessions ran their shell commands inside the OS layer. */
export type OsLayer =
  | { readonly state: "present"; readonly mechanism: "seatbelt" | "bubblewrap" }
  | { readonly state: "absent"; readonly reason: string; readonly noOsProtection: boolean };

const MECHANISM = { seatbelt: "Seatbelt", bubblewrap: "bubblewrap" } as const;

/** A badge in its normal state: a grey icon, no box. */
const QUIET: CSSProperties = {
  color: "var(--color-text-2)",
  background: "transparent",
  borderColor: "transparent",
  padding: 0,
};

/**
 * Present, the normal state, is quiet by default: a grey lock, with its words ("OS layer ·
 * Seatbelt") on hover and in its accessible name; ``quiet={false}`` draws the badge with its
 * words, for a place where it is the only value. Absent says so, with its reason on hover and in
 * the accessible name; native Windows says there is no OS protection at all; a run recorded
 * before the layer was measured says it was not recorded, never that it was present. An unusual
 * state always shows its words.
 */
export function OsLayerBadge({
  layer,
  quiet = true,
}: {
  readonly layer: OsLayer | null;
  /** Draw the present state as a quiet icon. Default true. */
  readonly quiet?: boolean;
}) {
  if (layer === null) {
    return (
      <span className="pg-badge pg-os-layer pg-os-layer-unrecorded">OS layer not recorded</span>
    );
  }
  if (layer.state === "present") {
    const words = `OS layer · ${MECHANISM[layer.mechanism]}`;
    if (quiet) {
      return (
        <span
          className="pg-badge pg-os-layer pg-os-layer-present pg-badge-quiet"
          title={`${words}: the agents' commands ran inside the operating system's sandbox.`}
          style={QUIET}
          data-quiet=""
        >
          <Icon name="lock" size={14} />
          <span className="pg-visually-hidden">{words}</span>
        </span>
      );
    }
    return (
      <span className="pg-badge pg-os-layer pg-os-layer-present">
        <Icon name="lock" size={11} />
        {words}
      </span>
    );
  }
  const word = layer.noOsProtection ? "No OS protection" : "OS layer absent";
  return (
    <span
      className="pg-badge pg-os-layer pg-os-layer-absent"
      title={layer.reason}
      aria-label={`${word}: ${layer.reason}`}
    >
      {word}
    </span>
  );
}
