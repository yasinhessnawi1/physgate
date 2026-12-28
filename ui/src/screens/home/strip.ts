/**
 * The active run's subtasks, each in one state read from the records: merged (the ledger holds
 * its merge commit; apart, one no reviewer approved: a fixed
 * rule accepted it although no review passed it, and no later try that passed its review has taken
 * its place, or its review was switched off), rejected (a
 * person, or apart, a fixed rule decided its escalation and rejected it, so it delivers
 * nothing), set aside for a decision (the log escalated it to the queue and no decision on it is
 * logged since), running (the run's next step is it), or not started (the ledger counts no
 * attempt). An escalation a person approved is no longer set aside: the subtask's state is what
 * came of it (merged, running, or attempted). A subtask that was
 * attempted and is none of these says so. The counts are a view over the ledger.
 */
import {
  decidedBy,
  RULES_SIGN_AS,
  ruleTookEffect,
  type RunEvent,
  successors,
  unapprovedModules,
} from "../../api/events";
import type { Decided } from "../../api/queue";
import type { LedgerLine } from "../../api/records";
import type { RunStatus } from "../../api/run";

export const STRIP_STATES = [
  "merged",
  "merged-unapproved",
  "rejected",
  "rejected-by-rule",
  "set-aside",
  "running",
  "tried",
  "not-started",
] as const;
export type StripState = (typeof STRIP_STATES)[number];

export const STRIP_WORDS: Readonly<Record<StripState, string>> = {
  merged: "merged",
  "merged-unapproved": "in the design, not approved by a reviewer",
  rejected: "rejected by a person, not delivered",
  "rejected-by-rule": "rejected by a fixed rule, not delivered",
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

/** Whether a queue decision is a rejection: the queue writes it as its word, then a reason. */
function isRejection(decision: string): boolean {
  return /^\s*reject\b/i.test(decision);
}

/** Whether a state is one a strip's legend lists only where a subtask is in it. */
export function onlyWhereFound(state: StripState): boolean {
  return (
    state !== "merged" && state !== "set-aside" && state !== "running" && state !== "not-started"
  );
}

/** Where an escalation stands: still to be decided, or rejected and by whom. */
export type Escalation = "set-aside" | "rejected" | "rejected-by-rule";

/**
 * Where each escalated subtask's escalation stands, read in the log's order: set aside while no
 * decision on it is logged, rejected once a person's rejection is, and absent once the subtask
 * merged, was returned for another attempt or was reopened (a decision acted on it). The queue's
 * decisions (``decided``) settle the rest: a run that only records decisions logs none, so its
 * escalation's item, decided in the queue, is rejected or approved there; an approved one is
 * absent, and its subtask reads as what its ledger says came of it.
 */
export function escalations(
  events: readonly RunEvent[],
  decided: readonly Decided[] = [],
): ReadonlyMap<string, Escalation> {
  const found = new Map<string, Escalation>();
  const items = new Map<string, string>();
  for (const e of events) {
    if (e.kind === "escalated") {
      found.set(e.subtask, "set-aside");
      items.set(e.subtask, e.itemId);
    } else if (e.kind === "subtask_rejected" && e.by === "person")
      found.set(
        e.subtask,
        decidedBy(events, e.itemId) === "rule" ? "rejected-by-rule" : "rejected",
      );
    else if (
      (e.kind === "merged" || e.kind === "attempt_returned" || e.kind === "subtask_reopened") &&
      found.get(e.subtask) === "set-aside"
    )
      found.delete(e.subtask);
  }
  for (const [subtask, standing] of [...found]) {
    if (standing !== "set-aside") continue;
    const decision = decided.findLast((d) => d.itemId === items.get(subtask));
    if (decision === undefined) continue;
    if (isRejection(decision.decision))
      found.set(subtask, decision.resolvedBy === RULES_SIGN_AS ? "rejected-by-rule" : "rejected");
    else found.delete(subtask);
  }
  return found;
}

/**
 * Whether the design holds a later try than the one a fixed rule accepted, and that later try
 * passed its review. Said only where the log holds both merges and the ledger holds the pass.
 */
function approvedSince(events: readonly RunEvent[], line: LedgerLine): boolean {
  if (line.review !== "pass") return false;
  const rule = events.findLastIndex(
    (e) =>
      e.kind === "rule_applied" &&
      e.rule === "merge_unapproved" &&
      e.subtask === line.id &&
      ruleTookEffect(events, e),
  );
  const [byRule, ...later] = events
    .slice(rule + 1)
    .flatMap((e) => (e.kind === "merged" && e.subtask === line.id ? [e.mergeCommit] : []));
  return byRule !== line.mergeCommit && later.some((commit) => commit === line.mergeCommit);
}

export function strip(
  lines: readonly LedgerLine[],
  events: readonly RunEvent[],
  status: RunStatus,
  queueDecided: readonly Decided[] = [],
): readonly StripCell[] {
  const decided = escalations(events, queueDecided);
  const unapproved = new Set(unapprovedModules(events));
  const replaced = successors(events);
  return latestLines(lines).flatMap((line) => {
    // A task started again is the one that took its place.
    if (replaced.has(line.id)) return [];
    const state: StripState =
      line.mergeCommit !== null
        ? (unapproved.has(line.id) && !approvedSince(events, line)) || line.review === "skipped"
          ? "merged-unapproved"
          : "merged"
        : (decided.get(line.id) ??
          (status.subtask === line.id ? "running" : line.attempts === 0 ? "not-started" : "tried"));
    return [{ subtask: line.id, state, attempts: line.attempts }];
  });
}

/** How many cells are in each state, every state listed. */
export function stripCounts(cells: readonly StripCell[]): Readonly<Record<StripState, number>> {
  const counts = Object.fromEntries(STRIP_STATES.map((s) => [s, 0])) as Record<StripState, number>;
  for (const cell of cells) counts[cell.state] += 1;
  return counts;
}
