/**
 * Where a run stands, as a person needs it said: going, appearing stopped with no end recorded,
 * waiting for a person or for the usage limit, halted, or ended. Read from the status route.
 *
 * "Appears stopped" is an inference, said as one: the run's next step is work, and its log has
 * been silent longer than a living run is after the line it last wrote. The server sends that
 * line's time, its age by the server's own clock (the browser's clock is never read, so a skew
 * between the two changes nothing), and the bound after it: after a session's spawn, the run's
 * session wall clock, where the session is stopped and its end written; after a retry's schedule,
 * its delay. After any other line a stage with no bound of its own may be running (the physics
 * gate, the OS layer's start), so no bound is sent and nothing is claimed. A run with short bounds
 * reads as appearing stopped only past its own bound and ``QUIET_MARGIN_S``. The session clock does
 * not run while the machine sleeps, so after a laptop wakes a session may go on for up to its wall
 * clock: the page may say the run appears stopped until the session's end is written, and says it
 * is going again at its next read of the status.
 */
import type { RunStatus } from "../api/run";
import {
  gateEndedIt,
  type RunEnd,
  runEndWords,
  unsignedEnd,
  waitsWords,
} from "../screens/home/runEnd";
import { countOf } from "./count";
import { dayAndMinute } from "./runs";

/**
 * The time past the longest step before a silent log is read as stopped: the stop of a session at
 * its wall clock, its stream read and its end settled. A living run has been seen to write its
 * session's end some six minutes after the wall clock; half an hour leaves room for a slow disk.
 */
export const QUIET_MARGIN_S = 30 * 60;

export type Phase =
  /** The next step is work and the log is not silent past the run's own bound. */
  | "going"
  /** The next step is work, but the log has been silent longer than a living run is after its last line. */
  | "stopped"
  /** The run stopped to wait for a person's decision. */
  | "waiting-person"
  /** Halted on the account's usage limit; a resume after the reset goes on. */
  | "waiting-limit"
  | "halted"
  /** The log ends at an incident whose halt is not written yet. */
  | "halt-owed"
  | "done";

/** What a run that appears stopped is said to be, with the time of its last record. */
export function stoppedWords(lastLineAt: string): string {
  return (
    `No activity since ${dayAndMinute(lastLineAt)}. ` +
    "The run appears to have stopped; nothing has been recorded since."
  );
}
/** What a run waiting on a person's decision is said to be. */
export const WAITING_WORDS = "Waiting for a person's decision; nothing runs until then.";

/** Whether the log has been silent longer than a living run is after its last line. */
export function silentTooLong(status: RunStatus): boolean {
  const silence = status.silentS ?? null;
  const bound = status.silenceBoundS ?? null;
  return silence !== null && bound !== null && silence > bound + QUIET_MARGIN_S;
}

/** Where the run stands, as its status says it. */
export function phaseOf(status: RunStatus): Phase {
  if (status.owedHalt !== null) return "halt-owed";
  if (status.halted !== null || status.kind === "halted")
    return status.halted?.reason === "usage_limit" ? "waiting-limit" : "halted";
  if (status.kind === "done" || status.kind === "unrun") return "done";
  // A run that records decisions acts on none: its escalated end waits on no one, and has ended.
  if (status.kind === "escalated" && status.acts === false) return "done";
  // Nor does one that acts and ended owing a sign-off whose item was decided: nothing can sign it.
  if (unsignedEnd(status) !== null) return "done";
  // Nor one whose whole design failed the gate with nothing open that can act: a decision on that
  // failure is recorded only, before it is made and after.
  if (status.kind === "escalated" && status.endedOnFailedGate === true) return "done";
  // The loop ends at this step: nothing runs until a person starts sizing's first pass again.
  if (status.kind === "restart_owed") return "done";
  // The loop returns at these steps: nothing runs until a person decides and the run is resumed.
  if (status.kind === "wait" || status.kind === "escalated") return "waiting-person";
  if (silentTooLong(status)) return "stopped";
  return "going";
}

/** The items put up after a run's end, which wait for a person however it ended. */
const AFTER_RUN: readonly string[] = ["drawing_release", "bom_line"];

/**
 * Of a run's open queue items, those that wait for a person. One that another item's decision
 * superseded waits for no one, nor does an item of a run that has ended and only records
 * decisions, but for the two kinds put up after a run's end. With no status read, or one that does
 * not say, every item is kept: an item is left out only where the record says it waits for no one.
 */
export function openForAPerson<T extends { readonly itemId: string; readonly source: string }>(
  open: readonly T[],
  status: RunStatus | null,
): readonly T[] {
  if (status === null) return open;
  const over = status.acts === false && phaseOf(status) === "done";
  return open.filter(
    (item) =>
      !Object.hasOwn(status.superseded, item.itemId) && (!over || AFTER_RUN.includes(item.source)),
  );
}

/** A duration in words: "2 h 18 min"; under a minute in seconds ("20 s"), never "0 min". */
export function durationWords(seconds: number): string {
  if (seconds < 1) return "under a second";
  if (Math.round(seconds) < 60) return `${String(Math.round(seconds))} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${String(minutes)} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${String(hours)} h ${String(minutes % 60)} min`;
  return `${String(Math.floor(hours / 24))} days`;
}

/** What a person reads of where a run stands: a badge, one short sentence, and the full record. */
export interface Standing {
  readonly phase: Phase;
  /** The badge's word where it is finer than the phase's ("Complete"); ``null`` for the phase's. */
  readonly word: string | null;
  /** One short plain sentence; ``null`` while the run is going. */
  readonly sentence: string | null;
  /** The record's own words in full, shown on demand; ``null`` when the sentence says it all. */
  readonly detail: string | null;
}

/** Each halt reason a run records, as a plain sentence. */
export const HALT_SENTENCES: Readonly<Record<string, string>> = {
  decomposition_failed: "Halted: the brief could not be split into subtasks.",
  incident: "Halted: the harness recorded an incident and stopped the run.",
  infrastructure_exhausted: "Halted: an agent's session would not run, and every retry was used.",
  credential_refused: "Halted: the account's sign-in was refused.",
  os_layer_unavailable: "Halted: the sandbox the agents run in would not start.",
  disk_full: "Halted: the disk was full.",
  role_not_built: "Halted: the run needs an agent role that is not built yet.",
  usage_limit: "Waiting for the usage limit to reset; a resume after it goes on.",
};

/** A module as a person names it: its subtask id without the digest the plan gave it. */
export function moduleName(subtask: string): string {
  return subtask.replace(/-[0-9a-f]{6}$/, "").replace(/-/g, " ");
}

const plural = (n: number, one: string, many = `${one}s`) => `${String(n)} ${n === 1 ? one : many}`;

/** A list of module names in words: "a", "a and b", "a, b and c". */
function namesWords(modules: readonly string[]): string {
  const names = modules.map(moduleName);
  return names.length < 2
    ? names.join("")
    : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1] ?? ""}`;
}

/**
 * How a run that records decisions and ended escalated ended: nothing waits on a person. What
 * failed, where the log says it (``why``), is said before that.
 */
export function recordedEndSentence(owed: readonly string[], why: string | null = null): string {
  const base =
    (why === null ? "Ended: this run" : `Ended: ${why}. This run`) +
    " recorded its decisions and acted on none, so nothing waits for you.";
  if (owed.length === 0) return base;
  const which = owed.length === 1 ? "module still owes" : "modules still owe";
  return `${base} The ${namesWords(owed)} ${which} a person's sign-off.`;
}

/**
 * How a run that acts ended escalated owing a sign-off nothing left in it can give: a person
 * decided each module's latest item, and no later item asks again.
 */
export function unsignedEndSentence(owed: readonly string[]): string {
  const which = owed.length === 1 ? "module's sign-off was" : "modules' sign-offs were";
  return (
    `Ended: the ${namesWords(owed)} ${which} not given, and no decision left in this run can ` +
    "give it. A new run is needed to complete it."
  );
}

/**
 * A complete run's badge: never the bare word where it holds an unapproved module, or where a
 * drawing or a line of the parts list waits. The badge is also shown with no sentence beside it.
 */
function completeWord(end: Extract<RunEnd, { kind: "complete" }>): string {
  const n = (end.unapproved ?? []).length;
  if (n > 0) return `Complete, ${String(n)} unapproved`;
  const waits = waitsWords(end.waits);
  return waits === null ? "Complete" : `Complete · ${waits}`;
}

/** What is said of the modules a rule accepted, each named: its review did not pass it. */
function unapprovedWords(modules: readonly string[]): string {
  const [it, its] = modules.length === 1 ? ["it", "its"] : ["them", "their"];
  return (
    `${countOf(modules.length, "unapproved module")}: ${namesWords(modules)}. A fixed rule of the ` +
    `run accepted ${it} although ${its} review did not pass; no person decided that.`
  );
}

/** ``sentence``, with every unapproved module of the run named after it. */
function withUnapproved(sentence: string, end: RunEnd | null): string {
  const held = end?.unapproved ?? [];
  return held.length === 0 ? sentence : `${sentence} It holds ${unapprovedWords(held)}`;
}

/** How an ended run ended, in one short sentence, and each unapproved module it holds. */
export function endSentence(end: RunEnd): string {
  if (end.kind === "complete" && (end.unapproved ?? []).length > 0)
    return `Complete with ${unapprovedWords(end.unapproved ?? [])}`;
  return withUnapproved(endedAs(end), end);
}

/** The gate's failure, as a run's end says it. */
const GATE_FAILED = "the whole-design gate did not pass";

function endedAs(end: RunEnd): string {
  if (end.kind === "complete") {
    const waits = waitsWords(end.waits);
    return `Complete: every module is declared complete${waits === null ? "" : `; ${waits}`}.`;
  }
  if (end.kind === "all-merged")
    return "Ended: every subtask merged and the whole-design gate passed.";
  if (end.recorded !== null)
    return recordedEndSentence(
      end.recorded,
      end.planHeld === true
        ? "the plan did not pass its review, and no design task was started"
        : gateEndedIt(end)
          ? GATE_FAILED
          : null,
    );
  if (end.waiting !== null && end.waiting > 0)
    return `Ended with ${plural(end.waiting, "decision")} still waiting for a person.`;
  if (end.unsigned !== null) return unsignedEndSentence(end.unsigned);
  if (end.announced !== null && end.announced !== end.planned)
    return "Ended: its log does not list every subtask the plan announced.";
  if (end.withheld !== null)
    return `Ended: the ${moduleName(end.withheld.module)} module was not completed.`;
  if (end.waiting === null && end.setAside > 0)
    return `Ended: ${plural(end.setAside, "subtask")} set aside for a person.`;
  if (end.planned === 0) return "Ended: nothing was planned.";
  if (end.merged < end.planned)
    return `Ended: ${String(end.merged)} of ${plural(end.planned, "subtask")} merged.`;
  if (end.gate === "not-run") return "Ended: the whole design was not gated.";
  if (end.gate === "not-pass") return `Ended: ${GATE_FAILED}.`;
  return "Ended.";
}

const RETRY = "its ordered retry never ran: ";

/**
 * How a run that ended with subtasks that never ran, or whose ordered retry never ran, says so,
 * naming each and why.
 */
export function unrunWords(status: RunStatus): { sentence: string; detail: string } | null {
  const never = status.neverRan ?? [];
  if (status.kind !== "unrun" || never.length === 0) return null;
  const names = namesWords(never.map((n) => n.subtask));
  const retried = never.every((n) => n.why.startsWith(RETRY));
  const which = retried
    ? never.length === 1
      ? "module's ordered retry never ran"
      : "modules' ordered retries never ran"
    : never.length === 1
      ? "module never ran"
      : "modules never ran";
  const first = never[0]?.why ?? "";
  const why = retried ? first.slice(RETRY.length) : first;
  return {
    sentence: `Ended: the ${names} ${which}${never.length === 1 ? `: ${why}` : ""}.`,
    detail: never
      .map((n) => {
        const without =
          n.ranWithout.length === 0 ? "" : `; ${namesWords(n.ranWithout)} merged without it`;
        return `${moduleName(n.subtask)}: ${n.why}${without}`;
      })
      .join(". "),
  };
}

/**
 * What an escalated end that owes a sign-off says of the modules that never ran, or ``null``: the
 * sign-off comes first, so the end is not ``unrun``, but a module never run is still named.
 */
export function neverRanDetail(status: RunStatus): string | null {
  const never = status.neverRan ?? [];
  if (status.kind !== "escalated" || never.length === 0) return null;
  const which = never.length === 1 ? "module never ran" : "modules never ran";
  return `Also, the ${namesWords(never.map((n) => n.subtask))} ${which}: ${never
    .map((n) => `${moduleName(n.subtask)}: ${n.why}`)
    .join(". ")}.`;
}

/**
 * How a run that acts on decisions ended when its whole design failed the gate: the failure first,
 * then any item still open (``waiting``), which no longer changes it.
 */
function failedGateSentence(waiting: number | null): string {
  if (waiting === null || waiting === 0) return `Ended: ${GATE_FAILED}.`;
  return (
    `Ended: ${GATE_FAILED}. ${plural(waiting, "decision")} still ` +
    `${waiting === 1 ? "waits" : "wait"} for a person, and cannot change that.`
  );
}

/**
 * Whether a person is the one to start a module again: not where fixed rules decide, since the run
 * does it there itself, and not said where the log that tells the two apart was not read.
 */
function personRestarts(end: RunEnd | null): boolean {
  return end !== null && end.rulesDecide !== true;
}

/** What a run that ended for sizing's first pass to be started again is said to be. */
function restartOwedWords(end: RunEnd | null): string {
  return (
    "Ended: sizing's first pass was rejected, so nothing after it was started. " +
    (personRestarts(end)
      ? "A person may start that pass again."
      : "That pass may be started again.")
  );
}

/** Each module that is not in an ended run's design, and whether it may be started again. */
function leftOutWords(status: RunStatus, end: RunEnd | null): string | null {
  const left = status.completeExcept ?? [];
  if (left.length === 0) return null;
  return `Not in the design: ${left
    .map(
      (m) =>
        `the ${moduleName(m.subtask)} module, which ` +
        (!m.restartable
          ? "cannot be started again"
          : personRestarts(end)
            ? "a person may start again"
            : "may be started again"),
    )
    .join("; ")}.`;
}

/** The parts of a detail that are there, each a sentence of its own, or ``null``. */
function detailOf(...parts: readonly (string | null)[]): string | null {
  const said = parts.filter((p) => p !== null);
  if (said.length === 0) return null;
  return said.map((p, i) => (i === said.length - 1 || p.endsWith(".") ? p : `${p}.`)).join(" ");
}

/**
 * Where ``status``'s run stands, in words; ``end`` is how an ended run ended, read from its log and
 * queue (``runEnd``), or ``null`` when they were not read.
 */
export function standingOf(status: RunStatus, end: RunEnd | null): Standing {
  const phase = phaseOf(status);
  switch (phase) {
    case "going":
      return { phase, word: null, sentence: null, detail: null };
    case "stopped": {
      const silence = status.silentS ?? 0;
      const bound = status.silenceBoundS ?? 0;
      return {
        phase,
        word: null,
        sentence:
          status.lastLineAt == null
            ? "The run appears to have stopped; nothing has been recorded for a long while."
            : stoppedWords(status.lastLineAt),
        detail:
          `The last record was written ${durationWords(silence)} ago, by the server's clock. ` +
          `After a record of that kind, a run that is still going writes its next within ` +
          `${durationWords(bound)}, and half an hour more for the harness's own work; this one ` +
          "has not. This is read from the records alone: no process is looked at.",
      };
    }
    case "waiting-person":
      return { phase, word: null, sentence: WAITING_WORDS, detail: neverRanDetail(status) };
    case "waiting-limit":
    case "halted": {
      const halt = status.halted;
      if (halt === null) return { phase, word: null, sentence: "Halted.", detail: null };
      return {
        phase,
        word: null,
        sentence: HALT_SENTENCES[halt.reason] ?? `Halted: ${halt.reason.replace(/_/g, " ")}.`,
        detail:
          phase === "waiting-limit"
            ? null
            : halt.incident === undefined
              ? `${halt.reason}: ${halt.detail}`
              : `${halt.reason}: ${halt.detail.replace(/\.+$/, "")}. ${halt.incident.detail}`,
      };
    }
    case "halt-owed":
      return {
        phase,
        word: null,
        sentence: "Halted: the harness recorded an incident; the run stops there.",
        detail: status.owedHalt === null ? null : `Halt owed · ${status.owedHalt.cause}`,
      };
    case "done": {
      const unrun = unrunWords(status);
      if (unrun !== null)
        return {
          phase,
          word: "Ended",
          sentence: withUnapproved(unrun.sentence, end),
          detail: unrun.detail,
        };
      const left = detailOf(neverRanDetail(status), leftOutWords(status, end));
      if (status.kind === "restart_owed")
        return {
          phase,
          word: "Ended",
          sentence: withUnapproved(restartOwedWords(end), end),
          detail: left,
        };
      if (end === null) {
        const sentence =
          status.kind !== "escalated"
            ? "Ended."
            : status.endedOnFailedGate === true && status.acts !== false
              ? `Ended: ${GATE_FAILED}.`
              : recordedEndSentence(
                  status.signaturesOwed ?? [],
                  status.endedOnFailedGate === true ? GATE_FAILED : null,
                );
        return { phase, word: null, sentence, detail: left };
      }
      const ended = end.kind === "ended" ? runEndWords(end) : null;
      if (status.endedOnFailedGate === true && status.acts === true && end.kind === "ended")
        return {
          phase,
          word: "Ended",
          sentence: withUnapproved(failedGateSentence(end.waiting), end),
          detail: detailOf(ended, left),
        };
      return {
        phase,
        word: end.kind === "complete" ? completeWord(end) : "Ended",
        sentence: endSentence(end),
        detail: detailOf(ended, left),
      };
    }
  }
}

/** What happens to a decision on a run that is not going, after the run's state. */
export const DECISION_RESUMED =
  "The decision is recorded now and taken up when the run is resumed.";

/**
 * Where the run stands, said beside an open item's decision, or ``null`` while the run is going.
 * A decision is offered in every state: the loop takes a queued decision up at its next boundary,
 * and the end of a run is one, so on a run that is not going a decision is recorded now and taken
 * up when the run is resumed.
 */
export function decisionPendingWords(phase: Phase): string | null {
  const state = RUN_STATE_WORDS[phase];
  return state === null ? null : `${state} ${DECISION_RESUMED}`;
}

const RUN_STATE_WORDS: Readonly<Record<Phase, string | null>> = {
  going: null,
  stopped: "This run appears to have stopped.",
  "waiting-person": "This run is waiting for a person's decision.",
  "waiting-limit": "This run is halted until the usage limit resets.",
  halted: "This run is halted.",
  "halt-owed": "This run is halted.",
  done: "This run has ended.",
};
