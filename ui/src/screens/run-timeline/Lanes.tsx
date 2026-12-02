/**
 * The run at a glance: one lane per design task, time across, and a bar per try, coloured by how
 * the try ended as the log records it. Accepted is a pass colour, redone (rejected, and a later
 * try followed) a warning colour, refused (rejected, and no try followed) a failure colour. A try
 * with no recorded end is neutral and dashed, never a pass; one still going is marked live. A bar
 * opens the try inspector.
 */
import type { RunEvent } from "../../api/events";
import type { GateCheck } from "../../api/run";
import type { GateMode } from "../../design/components/verdict/GateMode";
import { clockTime, instant } from "../../words/runs";
import { durationWords } from "../../words/standing";

export type TryEnd = "accepted" | "redone" | "refused" | "going" | "none";

export interface LaneTry {
  readonly attempt: number;
  readonly end: TryEnd;
  /** Milliseconds since the run's first line, where the try's first and last lines fall. */
  readonly from: number;
  readonly to: number;
  /** Whether the physics gate refused this try (under observe: would have). */
  readonly gateFailed: boolean;
}

export interface Lane {
  readonly subtask: string;
  readonly name: string;
  readonly tries: readonly LaneTry[];
}

export interface LaneSet {
  readonly lanes: readonly Lane[];
  /** The span the lanes cover, from the run's first line to its last, in milliseconds. */
  readonly span: number;
  readonly first: string | null;
  readonly last: string | null;
}

const END_WORDS: Readonly<Record<TryEnd, string>> = {
  accepted: "accepted",
  redone: "rejected, then tried again",
  refused: "rejected",
  going: "still going",
  none: "no result recorded",
};

const LEGEND: readonly TryEnd[] = ["accepted", "redone", "refused", "none"];

const LEGEND_WORDS: Readonly<Record<TryEnd, string>> = {
  accepted: "Accepted",
  redone: "Redone",
  refused: "Rejected",
  going: "Still going",
  none: "No result",
};

/**
 * The lines that belong to one try of one design task. A line that names a task and a try number
 * of another task (a module recorded complete names the declaring task's try) is not among them.
 */
const TRY_KINDS: ReadonlySet<RunEvent["kind"]> = new Set<RunEvent["kind"]>([
  "stage_entered",
  "session_ended",
  "gate_ran",
  "gate_skipped",
  "review_ran",
  "review_unavailable",
  "attempt_rejected",
  "merged",
  "completion_declared",
  "dispute_recorded",
  "arbitration_decided",
  "attempt_returned",
  "integration_state_issued",
]);

/** Each try of each planned design task, placed in time and ended as the log records it. */
export function lanesOf(
  events: readonly RunEvent[],
  names: ReadonlyMap<string, string>,
  checks: readonly GateCheck[],
  mode: GateMode,
  going: boolean,
): LaneSet {
  const stamped = events.filter((e) => !Number.isNaN(instant(e.ts)));
  const first = stamped[0]?.ts ?? null;
  const last = stamped.at(-1)?.ts ?? null;
  const t0 = first === null ? 0 : instant(first);
  const span = last === null ? 0 : Math.max(0, instant(last) - t0);
  // With no time to place the tries along, there is no strip: bars would lie on one another.
  if (span <= 0) return { lanes: [], span: 0, first, last };
  const lanes = [...names.entries()].flatMap(([subtask, name]) => {
    const mine = events.filter(
      (e): e is RunEvent & { readonly subtask: string; readonly attempt: number } =>
        TRY_KINDS.has(e.kind) &&
        "subtask" in e &&
        "attempt" in e &&
        e.subtask === subtask &&
        typeof e.attempt === "number",
    );
    const attempts = [...new Set(mine.map((e) => e.attempt))]
      .filter((a) => a > 0)
      .sort((a, b) => a - b);
    if (attempts.length === 0) return [];
    const latest = attempts.at(-1) ?? 0;
    const tries = attempts.map((attempt): LaneTry => {
      const lines = mine.filter((e) => e.attempt === attempt);
      const times = lines.map((e) => instant(e.ts) - t0).filter((t) => !Number.isNaN(t));
      const merged = lines.some((e) => e.kind === "merged");
      const rejected = lines.some((e) => e.kind === "attempt_rejected");
      const end: TryEnd = merged
        ? "accepted"
        : rejected
          ? attempt < latest
            ? "redone"
            : "refused"
          : going && attempt === latest
            ? "going"
            : "none";
      const gateFailed =
        mode !== "off" &&
        (lines.some((e) => e.kind === "gate_ran" && e.verdict === "fail") ||
          checks.some(
            (c) =>
              c.subtask === subtask && c.attempt === attempt && c.outcome === "fail" && c.blocking,
          ));
      return {
        attempt,
        end,
        from: times.length === 0 ? 0 : Math.min(...times),
        to: times.length === 0 ? 0 : Math.max(...times),
        gateFailed,
      };
    });
    return [{ subtask, name, tries }];
  });
  return { lanes, span, first, last };
}

/** A try in words, for its bar's name: "Sizing task, try 2: rejected, then tried again". */
export function tryWords(lane: Lane, t: LaneTry, observed: boolean): string {
  const gate = t.gateFailed
    ? observed
      ? "; the physics gate would have failed it (not enforced)"
      : "; the physics gate failed it"
    : "";
  return `${lane.name}, try ${String(t.attempt)}: ${END_WORDS[t.end]}${gate}`;
}

/** Where a bar sits along the lane, as percentages of the run's span; a bar is never invisible. */
function place(t: LaneTry, span: number): { readonly left: string; readonly width: string } {
  if (span <= 0) return { left: "0%", width: "100%" };
  const left = Math.min(99, (t.from / span) * 100);
  const width = Math.max(1.5, ((t.to - t.from) / span) * 100);
  return { left: `${left.toFixed(2)}%`, width: `${Math.min(width, 100 - left).toFixed(2)}%` };
}

export function Lanes({
  lanes,
  observed,
  selected,
  onOpen,
}: {
  readonly lanes: LaneSet;
  readonly observed: boolean;
  readonly selected: { readonly subtask: string; readonly attempt: number } | null;
  readonly onOpen: (subtask: string, attempt: number) => void;
}) {
  const { first, last, span } = lanes;
  return (
    <section
      className={observed ? "pg-card pg-lanes pg-lanes-observed" : "pg-card pg-lanes"}
      aria-label="Design tasks over time"
    >
      <header className="pg-lanes-head">
        <h3 className="pg-lanes-title">Design tasks and their tries</h3>
        {first !== null && last !== null && (
          <span className="pg-panel-note">
            {clockTime(first).slice(0, 5)} to {clockTime(last).slice(0, 5)} ·{" "}
            {durationWords(span / 1000)}
          </span>
        )}
      </header>
      <ul className="pg-lanes-list">
        {lanes.lanes.map((lane) => (
          <li key={lane.subtask} className="pg-lane">
            <span className="pg-lane-name">{lane.name}</span>
            <span className="pg-lane-track">
              {lane.tries.map((t) => {
                const where = place(t, span);
                const on =
                  selected !== null &&
                  selected.subtask === lane.subtask &&
                  selected.attempt === t.attempt;
                const words = tryWords(lane, t, observed);
                return (
                  <button
                    key={t.attempt}
                    type="button"
                    className={`pg-lane-try pg-lane-try-${t.end}${on ? " pg-lane-try-on" : ""}`}
                    data-end={t.end}
                    style={{ left: where.left, width: where.width }}
                    aria-label={words}
                    aria-pressed={on}
                    title={words}
                    onClick={() => {
                      onOpen(lane.subtask, t.attempt);
                    }}
                  >
                    {t.attempt}
                    {t.gateFailed && (
                      <span className="pg-lane-gate" aria-hidden="true">
                        {observed ? "!" : "×"}
                      </span>
                    )}
                  </button>
                );
              })}
            </span>
          </li>
        ))}
      </ul>
      <ul className="pg-lanes-legend" aria-label="What the colours mean">
        {LEGEND.map((end) => (
          <li key={end}>
            <span className={`pg-lane-swatch pg-lane-try-${end}`} aria-hidden="true" />
            {LEGEND_WORDS[end]}
          </li>
        ))}
        <li>
          <span className="pg-lane-gate pg-lane-gate-key" aria-hidden="true">
            {observed ? "!" : "×"}
          </span>
          {observed ? "The physics gate would have failed it" : "The physics gate failed it"}
        </li>
      </ul>
    </section>
  );
}
