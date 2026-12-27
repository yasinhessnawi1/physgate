/**
 * How a run that stopped ended, read from its log, its queue and the completions the server
 * reads from the record. Completion is a declaration (ARCH-051), so "Complete" is said only of a
 * run that plans a subtask declaring it: when every module but sizing's has its completion line
 * and the queue was read and holds no open item a decision can act on. An item a reopen
 * superseded is not one: nothing waits on it, and a decision on it is recorded only. Nor is a
 * drawing that waits for a signature, or a line of the parts list that failed its check: both are
 * put up after the run's end and no decision on either changes it, so the run stays "Complete"
 * and says what waits beside the word. A run
 * without one never reads "Complete": with every planned subtask merged (as many as the
 * decomposition announced), the whole-design gate's verdict a pass and nothing open, it reads
 * "All merged · gate passed". A warn is not a pass here:
 * the harness itself accepts only "pass" (outside observe mode) as clearing the whole-design gate.
 * Anything else is "Ended", with what is left, and a module's completion withheld is named with
 * the server's own reasons. A run that records decisions only and ended escalated waits on no
 * one, whatever its queue holds: no decision acts there, and the sign-offs owed are named instead.
 * A run that acts and ended escalated owing a sign-off whose latest item was decided (a reject)
 * waits on no one for it either: nothing left in the run can sign it, and it is named so.
 * A module a fixed rule accepted although its review did not pass is named, however the run ended:
 * such a run is never said plainly complete. A module started again counts once, by the task that
 * took its place, which must merge itself.
 * Counts are a view over the records, never a verdict.
 */
import { type RunEvent, successors, unapprovedModules } from "../../api/events";
import type { QueueItem } from "../../api/queue";
import type { ModuleCompletion, RunStatus } from "../../api/run";
import { countOf } from "../../words/count";

/** What the log says of the whole-design gate. */
export type IntegrationGate = "pass" | "not-pass" | "not-run";

/** What the log says of the fixed rules that decide in a run where a person would. */
interface ByRules {
  /** The modules a rule accepted although no review passed them; absent where none is. */
  readonly unapproved?: readonly string[];
  /** Whether rules decide in this run, and start a module again; absent where a person does. */
  readonly rulesDecide?: boolean;
}

/** The open items no decision on which changes the run, by kind. */
export interface AfterRunOpen {
  /** Drawings that wait for a person's signature. */
  readonly drawings: number;
  /** Lines of the parts list that failed their check. */
  readonly partsLines: number;
}

const NONE_AFTER_RUN: AfterRunOpen = { drawings: 0, partsLines: 0 };

export type RunEnd = ByRules &
  (
    | {
        readonly kind: "complete";
        /** What waits beside a complete run and cannot change it; absent where nothing does. */
        readonly waits?: AfterRunOpen;
      }
    | { readonly kind: "all-merged" }
    | {
        readonly kind: "ended";
        /** The first module, sizing's aside, not complete: the open reasons, or its state's words. */
        readonly withheld: { readonly module: string; readonly reasons: readonly string[] } | null;
        /** Open queue items, or ``null`` when the queue could not be read. */
        readonly waiting: number | null;
        readonly merged: number;
        readonly planned: number;
        /** How many subtasks the decomposition announced, or ``null`` when no such line exists. */
        readonly announced: number | null;
        readonly gate: IntegrationGate;
        /** Whether the gate was on for the whole design: only then does its failure end a run. */
        readonly gateOn?: boolean;
        /** Subtasks the log set aside for a person. */
        readonly setAside: number;
        /**
         * In a run that records decisions and ended escalated, the modules whose sign-off is owed:
         * no decision acts there, so nothing waits for a person. ``null`` for any other run.
         */
        readonly recorded: readonly string[] | null;
        /**
         * In a run that acts and ended escalated, the modules whose sign-off is owed with nothing
         * left in the run that can sign it: each one's latest item was decided. ``null`` otherwise.
         */
        readonly unsigned: readonly string[] | null;
        /** Whether the run still held its plan for a decision that never acted: nothing was started. */
        readonly planHeld?: boolean;
      }
  );

/** A module not complete with nothing open: why, by the state the server read. */
const STATE_WORDS: Readonly<Record<ModuleCompletion["state"], string>> = {
  complete: "complete",
  sign_off_owed: "a person's sign-off is owed",
  not_declared: "integration did not declare it complete",
  owed: "its completion line is owed",
  withheld: "withheld",
};

/**
 * How many of the queue's open items wait for a person, or ``null`` when the queue could not be
 * read: every one but those a reopen superseded.
 */
export function waitingFor(
  open: readonly QueueItem[] | null,
  superseded: RunStatus["superseded"],
): number | null {
  return open === null ? null : open.filter((i) => !Object.hasOwn(superseded, i.itemId)).length;
}

/**
 * Of the open items that wait (``waitingFor``), those no decision on which changes the run. The two
 * kinds are named one by one, so a kind added later counts against "Complete" until it is named.
 */
export function afterRunOpen(
  open: readonly QueueItem[] | null,
  superseded: RunStatus["superseded"],
): AfterRunOpen {
  const waiting = (open ?? []).filter((i) => !Object.hasOwn(superseded, i.itemId));
  return {
    drawings: waiting.filter((i) => i.source === "drawing_release").length,
    partsLines: waiting.filter((i) => i.source === "bom_line").length,
  };
}

/** What waits beside a complete run, in words that follow the word; ``null`` where nothing does. */
export function waitsWords(waits: AfterRunOpen | undefined): string | null {
  const { drawings, partsLines } = waits ?? NONE_AFTER_RUN;
  const said = [
    ...(drawings === 0
      ? []
      : [
          drawings === 1
            ? "a drawing waits for a signature"
            : `${String(drawings)} drawings wait for a signature`,
        ]),
    ...(partsLines === 0
      ? []
      : [
          partsLines === 1
            ? "a line of the parts list failed its check"
            : `${String(partsLines)} lines of the parts list failed their check`,
        ]),
  ];
  return said.length === 0 ? null : said.join(", and ");
}

/**
 * The modules whose sign-off is owed where the run records decisions only and ended escalated,
 * or ``null`` for any other run: there a person's decision acts, or the run has not ended so.
 */
export function recordedEnd(status: RunStatus): readonly string[] | null {
  return status.kind === "escalated" && status.acts === false
    ? (status.signaturesOwed ?? [])
    : null;
}

/**
 * The modules whose sign-off is owed with nothing left to sign it, where the run acts and ended
 * escalated and none of them has an item open to a decision; ``null`` for any other run, where
 * the server did not say which are open, and where the run is escalated for another open item
 * as well: a person's decision there is still owed, and the run waits for it.
 */
export function unsignedEnd(status: RunStatus): readonly string[] | null {
  const owed = status.signaturesOwed ?? [];
  const open = status.signaturesOpenToDecide;
  if (status.kind !== "escalated" || status.acts !== true || open === undefined) return null;
  if (status.endsOnSignaturesAlone === false) return null;
  return owed.length > 0 && owed.every((m) => !open.includes(m)) ? owed : null;
}

/** Whether the plan's review held the run, and no decision that acts let it go. */
function planHeldAtEnd(events: readonly RunEvent[]): boolean {
  const review = events.findLast((e) => e.kind === "design_review_ran");
  const held = review?.kind === "design_review_ran" ? review.heldItem : null;
  return (
    held !== null && !events.some((e) => e.kind === "decision_taken" && e.itemId === held && e.acts)
  );
}

/**
 * ``openItems`` is what waits for a person (``waitingFor``), or ``null`` when the queue could not be
 * read; ``recorded``, what ``recordedEnd`` gives; ``unsigned``, what ``unsignedEnd`` gives;
 * ``afterRun``, what ``afterRunOpen`` gives: how many of ``openItems`` cannot change the run.
 */
export function runEnd(
  events: readonly RunEvent[],
  openItems: number | null,
  completion: RunStatus["completion"],
  recorded: readonly string[] | null = null,
  unsigned: readonly string[] | null = null,
  afterRun: AfterRunOpen = NONE_AFTER_RUN,
): RunEnd {
  // A task started again is counted by the last one that took its place.
  const next = successors(events);
  const last = (id: string): string => {
    let now = id;
    const seen = new Set<string>();
    for (let to = next.get(now); to !== undefined && !seen.has(to); to = next.get(now)) {
      seen.add(to);
      now = to;
    }
    return now;
  };
  const planned = new Set(
    events.flatMap((e) => (e.kind === "subtask_planned" ? [last(e.subtask)] : [])),
  );
  const found = unapprovedModules(events);
  const byRules: ByRules = {
    ...(found.length === 0 ? {} : { unapproved: found }),
    ...(events.some((e) => e.kind === "run_started" && e.rulesDecide === true)
      ? { rulesDecide: true }
      : {}),
  };
  const merged = new Set(events.flatMap((e) => (e.kind === "merged" ? [e.subtask] : [])));
  const setAside = new Set(events.flatMap((e) => (e.kind === "escalated" ? [e.subtask] : [])));
  const announced = events.find((e) => e.kind === "decomposed");
  const count = announced?.kind === "decomposed" ? announced.subtasks : null;
  const ran = events.findLast((e) => e.kind === "integration_gate_ran");
  const gate: IntegrationGate =
    ran?.kind !== "integration_gate_ran" ? "not-run" : ran.verdict === "pass" ? "pass" : "not-pass";
  const mergedCount = [...planned].filter((s) => merged.has(s)).length;
  const consistent = count === null || count === planned.size;
  const counted = completion.modules.filter((m) => !m.sizing);
  if (completion.owner) {
    if (counted.length > 0 && counted.every((m) => m.state === "complete")) {
      if (openItems === 0) return { kind: "complete", ...byRules };
      // Every open item is one that cannot change the run, and nothing else is to be said of it:
      // no module without a passed review, no gate that failed, no sign-off or decision left over.
      const clean =
        found.length === 0 &&
        (ran?.kind !== "integration_gate_ran" || ["pass", "warn"].includes(ran.verdict)) &&
        recorded === null &&
        unsigned === null;
      if (clean && openItems === afterRun.drawings + afterRun.partsLines)
        return { kind: "complete", waits: afterRun, ...byRules };
    }
  } else if (
    planned.size > 0 &&
    mergedCount === planned.size &&
    consistent &&
    gate === "pass" &&
    openItems === 0
  )
    return { kind: "all-merged", ...byRules };
  const held = completion.owner ? counted.find((m) => m.state !== "complete") : undefined;
  return {
    kind: "ended",
    withheld:
      held === undefined
        ? null
        : {
            module: held.subtask,
            reasons:
              held.open.length > 0 ? held.open.map((o) => o.reason) : [STATE_WORDS[held.state]],
          },
    waiting: openItems,
    merged: mergedCount,
    planned: planned.size,
    announced: count,
    gate,
    ...(ran?.kind === "integration_gate_ran" && ran.mode === "on" ? { gateOn: true } : {}),
    setAside: setAside.size,
    recorded,
    unsigned,
    ...(planHeldAtEnd(events) && recorded !== null ? { planHeld: true } : {}),
    ...byRules,
  };
}

/** Whether a run that only recorded its decisions ended on the gate's failure on the whole design. */
export function gateEndedIt(end: Extract<RunEnd, { kind: "ended" }>): boolean {
  return end.gate === "not-pass" && end.gateOn === true;
}

/** The words for the run list's "where it stands" column, with any unapproved module named. */
export function runEndWords(end: RunEnd): string {
  const held = end.unapproved ?? [];
  const words = endWords(end);
  return held.length === 0
    ? words
    : `${words} · ${countOf(held.length, "unapproved module")}: ${held.map((id) => id.replace(/-[0-9a-f]{6}$/, "")).join(", ")}`;
}

function endWords(end: RunEnd): string {
  if (end.kind === "complete") {
    const waits = waitsWords(end.waits);
    return waits === null ? "Complete" : `Complete · ${waits}`;
  }
  if (end.kind === "all-merged") return "All merged · gate passed";
  if (end.recorded !== null) {
    const why =
      end.planHeld === true
        ? "the plan did not pass its review, nothing was started · "
        : gateEndedIt(end)
          ? "the whole-design gate did not pass · "
          : "";
    return end.recorded.length === 0
      ? `Ended · ${why}decisions recorded, none acted on`
      : `Ended · ${why}decisions recorded, none acted on · sign-off owed: ${end.recorded.join(", ")}`;
  }
  if (end.waiting !== null && end.waiting > 0)
    return `Ended · ${String(end.waiting)} waiting for you`;
  if (end.unsigned !== null) return `Ended · sign-off not given: ${end.unsigned.join(", ")}`;
  if (end.announced !== null && end.announced !== end.planned)
    return `Ended · log incomplete: ${String(end.planned)} of ${String(end.announced)} subtasks planned`;
  if (end.withheld !== null)
    return `Ended · ${end.withheld.module} not complete: ${end.withheld.reasons.join("; ")}`;
  if (end.waiting === null && end.setAside > 0)
    return `Ended · ${String(end.setAside)} set aside for a person`;
  if (end.planned === 0) return "Ended · nothing was planned";
  if (end.merged < end.planned) {
    const base = `${String(end.merged)} of ${String(end.planned)} merged`;
    return `Ended · ${base}${end.setAside > 0 ? ` · ${String(end.setAside)} set aside, decided` : ""}`;
  }
  if (end.gate === "not-run") return "Ended · the whole design was not gated";
  if (end.gate === "not-pass") return "Ended · the whole-design gate did not pass";
  return "Ended · its queue was not read";
}
