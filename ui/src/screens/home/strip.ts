/**
 * The active run's subtasks, each in one state read from the records: merged (the ledger holds
 * its merge commit), rejected (a person decided its escalation and rejected it, so it delivers
 * nothing), set aside for a decision (the log escalated it to the queue and no decision on it is
 * logged since), running (the run's next step is it), or not started (the ledger counts no
 * attempt). An escalation a person approved is no longer set aside: the subtask's state is what
 * came of it (merged, running, or attempted). A subtask that was
 * attempted and is none of these says so. The counts are a view over the ledger.
 */
import type { RunEvent } from "../../api/events";
import type { LedgerLine } from "../../api/records";
import type { RunStatus } from "../../api/run";

export const STRIP_STATES = [
  "merged",
  "rejected",
  "set-aside",
  "running",
  "tried",
  "not-started",
] as const;
export type StripState = (typeof STRIP_STATES)[number];

export const STRIP_WORDS: Readonly<Record<StripState, string>> = {
  merged: "merged",
  rejected: "rejected by a person, not delivered",
  "set-aside": "set aside for a decision",
  running: "running",
  tried: "attempted, not merged",
  "not-started": "not started",
};

export interface StripCell {
  readonly subtask: string;
  readonly state: StripState;
  readonly attempts: number;
}

/** The ledger's latest line per subtask, in the order the subtasks first appear. */
export function latestLines(lines: readonly LedgerLine[]): readonly LedgerLine[] {
  const order: string[] = [];
  const latest = new Map<string, LedgerLine>();
  for (const line of lines) {
    if (!latest.has(line.id)) order.push(line.id);
    latest.set(line.id, line);
  }
  return order.flatMap((id) => {
    const line = latest.get(id);
    return line === undefined ? [] : [line];
  });
}

/**
 * Where each escalated subtask's escalation stands, read in the log's order: set aside while no
 * decision on it is logged, rejected once a person's rejection is, and absent once the subtask
 * merged, was returned for another attempt or was reopened (a decision acted on it).
 */
export function escalations(
  events: readonly RunEvent[],
): ReadonlyMap<string, "set-aside" | "rejected"> {
  const found = new Map<string, "set-aside" | "rejected">();
  for (const e of events) {
    if (e.kind === "escalated") found.set(e.subtask, "set-aside");
    else if (e.kind === "subtask_rejected" && e.by === "person") found.set(e.subtask, "rejected");
    else if (
      (e.kind === "merged" || e.kind === "attempt_returned" || e.kind === "subtask_reopened") &&
      found.get(e.subtask) === "set-aside"
    )
      found.delete(e.subtask);
  }
  return found;
}

export function strip(
  lines: readonly LedgerLine[],
  events: readonly RunEvent[],
  status: RunStatus,
): readonly StripCell[] {
  const decided = escalations(events);
  return latestLines(lines).map((line) => {
    const state: StripState =
      line.mergeCommit !== null
        ? "merged"
        : (decided.get(line.id) ??
          (status.subtask === line.id ? "running" : line.attempts === 0 ? "not-started" : "tried"));
    return { subtask: line.id, state, attempts: line.attempts };
  });
}

/** How many cells are in each state, every state listed. */
export function stripCounts(cells: readonly StripCell[]): Readonly<Record<StripState, number>> {
  const counts = Object.fromEntries(STRIP_STATES.map((s) => [s, 0])) as Record<StripState, number>;
  for (const cell of cells) counts[cell.state] += 1;
  return counts;
}
