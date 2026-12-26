/**
 * A run's event log as timeline rows: a sentence first, its actor, a short meta line and a
 * trailing verdict. A design task is named by its area ("Sizing task") and a go at it is a try;
 * ids, commits and sizes are kept out of the sentence and the meta line, in the row's fold. Every sentence is built from the fields the line records and nothing else:
 * no cause, no advice, no comparison the record lacks. Lines that say nothing a person reads
 * (stage markers, token counts, worktree clean-ups) make no row. What a fixed rule of the run
 * decided is said as the rule's, never as a person's.
 */
import {
  decidedBy,
  type RELEASED_HOW,
  type RunEvent,
  ruleTookEffect,
  RULES_SIGN_AS,
  successors,
} from "../../api/events";
import type { GateCheck } from "../../api/run";
import type { GateMode } from "../../design/components/verdict/GateMode";
import type { Verdict } from "../../design/components/verdict/verdict";
import type { Quantity } from "../../design/quantity";
import { type Actor, eventActor, GATE, type Models } from "../../words/actors";
import { checkWords } from "../../words/checks";
import { nodeLabel, quantityLabel } from "../../words/humanise";
import { releasedWords as partsReleasedWords } from "../../words/parts";
import { causeWords, compactionWords, triesWords } from "../../words/review";
import { countOf } from "../../words/count";
import { ruleRowWords } from "../../words/rules";
import { HALT_SENTENCES } from "../../words/standing";

export type RowEnd =
  | { readonly kind: "gate"; readonly mode: GateMode; readonly outcome: Verdict }
  /** A gate line whose recorded mode the interface does not know: shown as written, never as on. */
  | { readonly kind: "gate-unknown-mode"; readonly mode: string; readonly outcome: Verdict }
  | { readonly kind: "gate-off" }
  | { readonly kind: "no-verdict" }
  | { readonly kind: "review"; readonly verdict: string };

export interface Row {
  readonly key: string;
  readonly seq: number;
  readonly ts: string;
  /** 0 the run, 1 a design task, 2 a try. */
  readonly depth: 0 | 1 | 2;
  /** Who wrote the line, or none when the record maps to no actor. */
  readonly actor: Actor | null;
  readonly sentence: string;
  /** The rest of a long finding the sentence opens with, shown folded; ``null`` when it fits. */
  readonly more: string | null;
  /** What the fold's control says, when it folds something other than the rest of a finding. */
  readonly moreLabel?: string;
  /** A recorded value the sentence names, drawn as a quantity after it. */
  readonly value: Quantity | null;
  /** A value the sentence ends on, drawn straight after it rather than as recorded beside it. */
  readonly valueInline?: boolean;
  readonly meta: string;
  readonly end: RowEnd | null;
  readonly subtask: string | null;
  readonly attempt: number | null;
  /**
   * A planning step a person rarely needs (the tasks planned, the hand-overs between them): the
   * timeline folds a run of these into one line. Never set on a row with a verdict or a warning.
   */
  readonly plumbing?: boolean;
}

/**
 * ``values``, with each task that took another's place (a restart) straight after it, given what
 * ``of`` makes of the first one's value and the restart's number.
 */
function withRestarts(
  events: readonly RunEvent[],
  values: ReadonlyMap<string, string>,
  of: (value: string, restart: number) => string,
): ReadonlyMap<string, string> {
  const next = successors(events);
  if (next.size === 0) return values;
  const all = new Map<string, string>();
  for (const [id, value] of values) {
    all.set(id, value);
    let to = next.get(id);
    for (let n = 1; to !== undefined && !all.has(to); n += 1) {
      all.set(to, of(value, n));
      to = next.get(to);
    }
  }
  return all;
}

/** A task started again, named by the one it took the place of: "Control task (restart 1)". */
function restarted(name: string, n: number): string {
  return `${name} (restart ${String(n)})`;
}

/** Each subtask's name as a person reads it: "Subtask 2", by the order the run planned them. */
export function subtaskNames(events: readonly RunEvent[]): ReadonlyMap<string, string> {
  const names = new Map<string, string>();
  for (const e of events)
    if (e.kind === "subtask_planned") names.set(e.subtask, `Subtask ${String(names.size + 1)}`);
  return withRestarts(events, names, restarted);
}

/**
 * Each design task's name on the timeline, by the area its role works in: "Sizing task". A role
 * the plan gives more than one task is numbered in plan order: "Sizing task 1", "Sizing task 2".
 */
export function taskNames(events: readonly RunEvent[]): ReadonlyMap<string, string> {
  const planned = events.flatMap((e) => (e.kind === "subtask_planned" ? [e] : []));
  const total = new Map<string, number>();
  for (const e of planned) total.set(e.role, (total.get(e.role) ?? 0) + 1);
  const seen = new Map<string, number>();
  const names = new Map<string, string>();
  for (const e of planned) {
    if (names.has(e.subtask)) continue;
    const n = (seen.get(e.role) ?? 0) + 1;
    seen.set(e.role, n);
    const area = capital(e.role.replaceAll("_", " "));
    names.set(
      e.subtask,
      (total.get(e.role) ?? 1) > 1 ? `${area} task ${String(n)}` : `${area} task`,
    );
  }
  return withRestarts(events, names, restarted);
}

/** Each subtask's role, as planned; one started again keeps the role it had. */
export function subtaskRoles(events: readonly RunEvent[]): Readonly<Record<string, string>> {
  const roles = new Map<string, string>();
  for (const e of events) if (e.kind === "subtask_planned") roles.set(e.subtask, e.role);
  return Object.fromEntries(withRestarts(events, roles, (role) => role));
}

/**
 * Who the log says decides an item: the rules or a person once it is decided, and before that a
 * person, or no one named (``unsaid``) in a run whose fixed rules decide where a person would.
 */
type Decider = "rule" | "person" | "unsaid";

interface Deciders {
  /** Who decided the item; the run's own kind where no line decides it or the row names none. */
  readonly of: (itemId: string | null) => Decider;
  /** What a rule's line did: it took effect, or it was written and its decision was not taken. */
  readonly took: (line: Extract<RunEvent, { kind: "rule_applied" }>) => boolean;
  /** Whether a rule's own row tells this decision already. */
  readonly told: (line: Extract<RunEvent, { kind: "decision_taken" }>) => boolean;
}

function decidersOf(events: readonly RunEvent[]): Deciders {
  const ruled = events.some((e) => e.kind === "run_started" && e.rulesDecide === true);
  return {
    of: (itemId) => decidedBy(events, itemId) ?? (ruled ? "unsaid" : "person"),
    took: (line) => ruleTookEffect(events, line),
    told: (taken) =>
      events.some(
        (e) => e.kind === "rule_applied" && e.itemId === taken.itemId && ruleTookEffect(events, e),
      ),
  };
}

/** A design task set aside, by who decides it. */
const SET_ASIDE: Readonly<Record<Decider, string>> = {
  person: "Set aside for a person to decide.",
  rule: "Set aside for a decision, which a fixed rule of the run made.",
  unsaid: "Set aside for a decision.",
};

/** Where an item goes to be decided: "a person", "a fixed rule", or the queue where no one is named. */
const TO: Readonly<Record<Decider, string>> = {
  person: "a person",
  rule: "a fixed rule of the run",
  unsaid: "the decision queue",
};

/** Who ordered or chose what a row tells. */
const WHO: Readonly<Record<Decider, string>> = {
  person: "a person",
  rule: "a fixed rule of the run",
  unsaid: "a queue decision",
};

function capital(text: string): string {
  return `${(text[0] ?? "").toUpperCase()}${text.slice(1)}`;
}

const MODE_WORDS: Readonly<Record<GateMode, string>> = {
  on: "with the physics gate on",
  observe: "with the physics gate only watching: a failure does not stop the work",
  off: "with the physics gate off: nothing is checked",
};

const SKIPPED_REASONS: Readonly<Record<string, string>> = {
  not_all_merged: "not every design task was accepted",
  "gate_mode=off": "the physics gate is off for this run",
  nothing_planned: "nothing was planned",
  plan_rejected: "a person rejected the plan",
};

/** The longest first line a finding gets on a row before the rest is folded away. */
const FIRST_LINE = 160;

/** What a row's fold says when it holds only ids, commits and sizes. */
export const TECHNICAL = "Technical details";

/**
 * What ended a follow-up's, or a fix's after a rejected sign-off, one try without being accepted,
 * in words: the record's own reason, never a model's. A reason not known here is shown as written.
 */
const NOT_MERGED_WORDS: Readonly<Record<string, string>> = {
  rejected: "the gate or its review rejected it",
  blocked: "its review was blocked",
  no_verdict: "its review reached no verdict",
  for_a_person: "it was set aside for a person",
};

/** ``why`` a one-try follow-up or fix ended without being accepted, in words. */
export function notMergedWords(why: string): string {
  return NOT_MERGED_WORDS[why] ?? why.replace(/_/g, " ");
}

/**
 * A finding as a short first line and the rest: the first sentence (or line), cut at a word when
 * it is still long. Nothing is dropped; the rest is every character after the first line.
 */
export function firstLine(text: string): { readonly head: string; readonly rest: string | null } {
  const whole = text.trim();
  const end = /[.!?](\s|$)|\n/.exec(whole);
  let cut = end === null ? whole.length : end.index + (whole[end.index] === "\n" ? 0 : 1);
  let ellipsis = false;
  if (cut > FIRST_LINE) {
    const space = whole.lastIndexOf(" ", FIRST_LINE);
    cut = space > 0 ? space : FIRST_LINE;
    ellipsis = true;
  }
  const rest = whole.slice(cut).trim();
  const head = whole.slice(0, cut).trim();
  return { head: ellipsis ? `${head}…` : head, rest: rest === "" ? null : rest };
}

function verdictOf(text: string): Verdict | null {
  return text === "pass" || text === "fail" || text === "warn" || text === "unchecked"
    ? text
    : null;
}

/** A gate line's end in the mode it records; a mode not known is shown as written, never as on. */
function gateEnd(mode: string, outcome: Verdict): RowEnd {
  return mode === "on" || mode === "observe" || mode === "off"
    ? { kind: "gate", mode, outcome }
    : { kind: "gate-unknown-mode", mode, outcome };
}

/** A quantity of a node in words: "Current draw on Drive motor". */
function named(quantity: string, node: string): string {
  return `${quantityLabel(quantity)} on ${nodeLabel(node)}`;
}

/** "try 2". */
function tryOf(attempt: number): string {
  return `try ${String(attempt)}`;
}

/** A dispute's ruling, by the level that stands. */
function rulingWords(level: string, attempt: number, what: string, by: Decider): string {
  const a = tryOf(attempt);
  switch (level) {
    case "gate":
      return `The physics gate refused ${a}, so its refusal stands over the dispute of ${what}`;
    case "person":
      return `${capital(WHO[by])}'s choice stands: ${a} holds the value chosen for ${what}`;
    case "sizing":
      return `Sizing's value of ${what} stands over ${a}'s dispute`;
    default:
      return `The dispute of ${what} goes to ${TO[by]}`;
  }
}

/** A failed contract clause's ruling: the gate's, or a person's. */
function clauseWords(event: Extract<RunEvent, { kind: "contract_ruled" }>, by: Decider): string {
  const iface = nodeLabel(event.interface);
  if (event.quantity === null && event.level !== "gate")
    return `Interface ${iface} has no quantity, and a side is not joined to it: ruled for ${TO[by]}`;
  const clause =
    event.quantity === null
      ? `interface ${iface}`
      : `the agreed value ${quantityLabel(event.quantity)} on interface ${iface}`;
  return event.level === "gate"
    ? `The physics gate's refusal stands over ${clause}`
    : `${capital(clause)} failed: ruled for ${TO[by]}`;
}

/** What a decision that does not act is said to be: held for the operator, or recorded only. */
function doesNotAct(taken: Extract<RunEvent, { kind: "decision_taken" }>): string {
  if (taken.acts) return "";
  return taken.held
    ? "; it is held, and counts only once the operator confirms it"
    : "; it is recorded only";
}

/** What ended a task with nothing accepted, by whose decision it rests on. */
function rejectedWords(by: string, who: Decider): string {
  switch (by) {
    case "person":
      return who === "unsaid" ? "as a queue decision ordered" : `as ${WHO[who]}'s decision ordered`;
    case "fix_not_accepted":
      return `the fix ${WHO[who]} ordered was not accepted`;
    case "closing_pass":
      return `sizing's closing pass ended without accepting the value ${WHO[who]} chose`;
    default:
      return by;
  }
}

/** The ids a row's technical fold holds, one per line, or ``null`` when there are none. */
function technical(parts: readonly string[]): string | null {
  return parts.length === 0 ? null : parts.join("\n");
}

/** One line as a row, or ``null`` for a line no person reads as an event. */
function rowOf(
  event: RunEvent,
  names: ReadonlyMap<string, string>,
  roles: Readonly<Record<string, string>>,
  models: Models,
  checks: readonly GateCheck[] | undefined,
  going: boolean,
  deciders: Deciders,
): Row | null {
  const row = sentenceRow(event, names, roles, models, checks, going, deciders);
  if (row === null) return null;
  const { ids, ...rest } = row;
  const tech = technical(ids ?? []);
  if (tech === null) return rest;
  // Ids, commits and sizes join the row's fold: under the rest of a finding when it has one, as
  // the fold's own content when it has none. They are never in the row's sentence or meta line.
  return rest.more === null
    ? { ...rest, more: tech, moreLabel: TECHNICAL }
    : { ...rest, more: `${rest.more}\n\n${TECHNICAL}:\n${tech}` };
}

type Built = Row & { readonly ids?: readonly string[] };

function sentenceRow(
  event: RunEvent,
  names: ReadonlyMap<string, string>,
  roles: Readonly<Record<string, string>>,
  models: Models,
  checks: readonly GateCheck[] | undefined,
  going: boolean,
  deciders: Deciders,
): Built | null {
  const actor = eventActor(event, roles, models);
  const base = {
    key: String(event.seq),
    seq: event.seq,
    ts: event.ts,
    actor,
    value: null,
    more: null,
    end: null,
    subtask: null,
    attempt: null,
  };
  const subtaskName = (id: string) => names.get(id) ?? id;
  switch (event.kind) {
    case "run_started":
      return {
        ...base,
        depth: 0,
        sentence: `Run started ${MODE_WORDS[event.mode]}`,
        meta: "",
        ids: [`run ${event.runId}`],
      };
    case "decomposed":
      return {
        ...base,
        depth: 0,
        sentence: `Split the brief into ${countOf(event.subtasks, "design task")}`,
        meta: "",
        ...(event.interfaceNodes.length === 0
          ? {}
          : {
              more: `Values the design tasks share: ${event.interfaceNodes.map((n) => nodeLabel(n)).join(", ")}`,
              moreLabel: "Details",
            }),
        ids: event.interfaceNodes.length === 0 ? [] : [event.interfaceNodes.join(", ")],
      };
    case "parts_released":
      return {
        ...base,
        depth: 0,
        sentence: partsReleasedWords(event.choices),
        meta: countOf(event.choices.length, "part"),
      };
    case "subtask_planned":
      return {
        ...base,
        depth: 1,
        sentence: `Planned the ${subtaskName(event.subtask).toLowerCase()}`,
        meta: "",
        subtask: event.subtask,
        plumbing: true,
      };
    case "session_ended": {
      // An infrastructure end names its cause as recorded, the account's usage limit among them.
      const sentence =
        event.outcome === "completed"
          ? `${capital(tryOf(event.attempt))} finished`
          : event.outcome === "infrastructure"
            ? `${capital(tryOf(event.attempt))} stopped on a fault outside the design${event.cause === null ? "" : ` (${event.cause})`}`
            : `${capital(tryOf(event.attempt))} ended as ${event.outcome}`;
      return {
        ...base,
        depth: 2,
        sentence,
        meta: subtaskName(event.subtask),
        subtask: event.subtask,
        attempt: event.attempt,
      };
    }
    case "gate_ran": {
      const outcome = verdictOf(event.verdict);
      const failed = event.verdict === "fail";
      const sentence = failed
        ? capital(event.finding)
        : event.verdict === "pass"
          ? `The physics gate passed ${tryOf(event.attempt)}`
          : `The physics gate recorded ${event.verdict} on ${tryOf(event.attempt)}`;
      return {
        ...base,
        depth: 2,
        sentence,
        value: failed ? event.value : null,
        meta: `${failed && event.failingCheck !== null ? `${checkWords(event.failingCheck).name.toLowerCase()} · ` : ""}${subtaskName(event.subtask)} · ${tryOf(event.attempt)}`,
        end: outcome === null ? null : gateEnd(event.mode, outcome),
        subtask: event.subtask,
        attempt: event.attempt,
      };
    }
    case "gate_skipped":
      return {
        ...base,
        depth: 2,
        sentence: `The physics gate did not run on ${tryOf(event.attempt)}`,
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)}`,
        end: { kind: "gate-off" },
        subtask: event.subtask,
        attempt: event.attempt,
      };
    case "review_ran": {
      const first = event.finding === null ? null : firstLine(event.finding);
      return {
        ...base,
        depth: 2,
        sentence:
          event.verdict === "pass"
            ? `The reviewer passed ${tryOf(event.attempt)}`
            : event.verdict === "fail"
              ? `The reviewer refused ${tryOf(event.attempt)}${first === null ? "" : `: ${first.head}`}`
              : `The review of ${tryOf(event.attempt)} ended ${event.verdict}${first === null ? "" : `: ${first.head}`}`,
        more: first?.rest ?? null,
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)}${compactionWords(event.compactions)}`,
        end: { kind: "review", verdict: event.verdict },
        subtask: event.subtask,
        attempt: event.attempt,
      };
    }
    case "review_unavailable":
      return {
        ...base,
        depth: 2,
        sentence: `Review of ${tryOf(event.attempt)} reached no verdict: ${causeWords(event.cause)}${triesWords(event.detail)}`,
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)}${compactionWords(event.compactions)}`,
        end: { kind: "review", verdict: "no verdict" },
        subtask: event.subtask,
        attempt: event.attempt,
      };
    case "attempt_rejected":
      return {
        ...base,
        depth: 2,
        sentence: `${capital(tryOf(event.attempt))} rejected: ${event.finding}`,
        meta: `finding from the ${event.findingSource === "gate" ? "physics gate" : event.findingSource} · ${subtaskName(event.subtask)}`,
        subtask: event.subtask,
        attempt: event.attempt,
      };
    case "escalated":
      return {
        ...base,
        depth: 1,
        sentence: `${SET_ASIDE[deciders.of(event.itemId)]}${going ? " The run goes on with the other design tasks." : ""}`,
        meta: subtaskName(event.subtask),
        subtask: event.subtask,
        ids: [`item ${event.itemId}`],
      };
    case "merged":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)}: ${tryOf(event.attempt)} accepted into the design`,
        meta: "",
        subtask: event.subtask,
        attempt: event.attempt,
        ids: event.mergeCommit === null ? [] : [`commit ${event.mergeCommit.slice(0, 7)}`],
      };
    case "integration_gate_ran": {
      const outcome = verdictOf(event.verdict);
      const left = (checks ?? []).filter(
        (c) => c.subtask === "integration" && c.seq === event.seq && c.outcome === "unchecked",
      ).length;
      return {
        ...base,
        depth: 0,
        sentence: "The physics gate checked the whole design",
        meta: left === 0 ? "whole design" : `whole design · ${String(left)} left unchecked`,
        end: outcome === null ? null : gateEnd(event.mode, outcome),
      };
    }
    case "integration_gate_skipped":
      return {
        ...base,
        depth: 0,
        sentence: `The physics gate did not check the whole design: ${SKIPPED_REASONS[event.reason] ?? event.reason}`,
        meta: "whole design",
      };
    case "completion_declared":
      return {
        ...base,
        depth: 2,
        sentence:
          event.modules.length === 0
            ? `${capital(tryOf(event.attempt))} reported no module finished`
            : `${capital(tryOf(event.attempt))} reported finished: ${event.modules.map(subtaskName).join(", ")}`,
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)}`,
        subtask: event.subtask,
        attempt: event.attempt,
      };
    case "module_completed":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)} recorded finished`,
        meta: `reported by ${tryOf(event.attempt)} of the ${subtaskName(event.declaredBy).toLowerCase()}`,
        subtask: event.subtask,
      };
    case "contract_pairs_planned":
      return {
        ...base,
        depth: 0,
        sentence: `Planned ${String(event.pairs.length)} ${event.pairs.length === 1 ? "hand-over" : "hand-overs"} of agreed values between design areas`,
        meta: "",
        more: event.pairs.map((p) => `${p.producer} to ${p.consumer}`).join(", "),
        moreLabel: "Which ones",
        plumbing: true,
      };
    case "contract_tested":
      return {
        ...base,
        depth: 0,
        sentence: `The values ${event.pair.producer} hands to ${event.pair.consumer} ${event.outcome === "pass" ? "held" : event.outcome === "fail" ? "failed" : `recorded ${event.outcome}`}`,
        meta: event.first ? "first test" : "retest",
        ids: event.pair.interfaces.length === 0 ? [] : [event.pair.interfaces.join(", ")],
      };
    case "integration_state_issued":
      return {
        ...base,
        depth: 2,
        sentence: `Gave ${tryOf(event.attempt)} the design as it stands`,
        meta: subtaskName(event.subtask),
        subtask: event.subtask,
        attempt: event.attempt,
        plumbing: true,
        ids: [countOf(event.length, "byte")],
      };
    case "dispute_recorded":
      return {
        ...base,
        depth: 2,
        sentence: `${capital(tryOf(event.attempt))} disputes sizing's value of ${named(event.quantity, event.node)}, proposing`,
        value: event.proposed,
        valueInline: true,
        // The agent's own text, which nothing checks: folded, and said to be the agent's.
        more: `The AI agent's reason, in its own words, which nothing checks: ${event.reason}`,
        moreLabel: "The AI agent's reason",
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)}`,
        subtask: event.subtask,
        attempt: event.attempt,
        ids: [`${event.node} · ${event.quantity}`],
      };
    case "arbitration_decided":
      return {
        ...base,
        depth: 2,
        sentence: rulingWords(
          event.level,
          event.attempt,
          named(event.quantity, event.node),
          deciders.of(null),
        ),
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)} · sizing's value from revision ${String(event.heldRevision)}`,
        subtask: event.subtask,
        attempt: event.attempt,
      };
    case "contract_ruled":
      return {
        ...base,
        depth: 0,
        sentence: clauseWords(event, deciders.of(null)),
        meta: `contract · ${String(event.failing)} failing ${event.failing === 1 ? "node" : "nodes"}`,
      };
    case "contract_item_raised":
      return {
        ...base,
        depth: 0,
        sentence: `A failed contract between design areas was sent to ${TO[deciders.of(event.itemId)]}`,
        meta: "contract",
        ids: [`item ${event.itemId}`],
      };
    case "attempt_returned":
      return {
        ...base,
        depth: 2,
        sentence: `Sizing's closing pass was accepted; ${tryOf(event.attempt)} is judged again from its finished work, with no new AI session`,
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)}`,
        subtask: event.subtask,
        attempt: event.attempt,
        ids: [`item ${event.itemId}`],
      };
    case "subtask_reopened":
      return {
        ...base,
        depth: 1,
        sentence:
          event.itemId === null
            ? `${subtaskName(event.subtask)} reopened for ${tryOf(event.attempt)}, once and by code: sizing's closing pass changed values its parts depend on (${String(event.owed)} owed ${event.owed === 1 ? "link" : "links"}); its earlier accepted try stays on the record`
            : `${subtaskName(event.subtask)} reopened for ${tryOf(event.attempt)}, as ${WHO[deciders.of(event.itemId)]}'s choice ordered; its earlier accepted try stays on the record`,
        meta: "",
        subtask: event.subtask,
        ids: [
          ...(event.itemId === null ? [] : [`item ${event.itemId}`]),
          `earlier commit ${event.mergeCommit.slice(0, 7)}`,
        ],
      };
    case "follow_up_ended":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)}'s follow-up ended without being accepted (${notMergedWords(event.why)}), and is not retried; its earlier accepted try stands`,
        meta: tryOf(event.attempt),
        subtask: event.subtask,
      };
    case "sign_offs_raised":
      return {
        ...base,
        depth: 1,
        sentence: `${deciders.of(event.raised[0]?.itemId ?? null) === "person" ? "A person's" : "A"} sign-off was asked for ${event.raised
          .map((r) => `the ${subtaskName(r.module).toLowerCase()}`)
          .join(", ")}, after the ${subtaskName(event.subtask).toLowerCase()} was accepted`,
        meta: tryOf(event.attempt),
        subtask: event.subtask,
        attempt: event.attempt,
        ids: event.raised.map((r) => `item ${r.itemId}`),
      };
    case "sign_off_raised_again":
      return {
        ...base,
        depth: 1,
        sentence: `The ${subtaskName(event.module).toLowerCase()}'s sign-off was asked for again: the values it binds had moved with no item raised on them, found ${event.found === "merge" ? `after the ${subtaskName(event.subtask).toLowerCase()} was accepted` : "where its completion was due"}`,
        meta: tryOf(event.attempt),
        subtask: event.module,
        ids: [`item ${event.itemId}`],
      };
    case "no_follow_up_owed":
      return {
        ...base,
        depth: 0,
        sentence:
          "No follow-up is owed before the whole-design check; the run waits for " +
          (deciders.of(null) === "person" ? "a person's sign-off" : "a sign-off"),
        meta: "whole design",
      };
    case "sign_off_fix_ended":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)}'s one fix after a rejected sign-off ended without being accepted (${notMergedWords(event.why)}), and is not retried: its earlier accepted try stands, its sign-off stays owed, and nothing left in this run can give it`,
        meta: tryOf(event.attempt),
        subtask: event.subtask,
      };
    case "subtask_rejected": {
      const why = rejectedWords(event.by, deciders.of(event.itemId));
      return {
        ...base,
        depth: 1,
        sentence:
          event.by === "person"
            ? `${subtaskName(event.subtask)} ended rejected, ${why}`
            : `${subtaskName(event.subtask)} ended rejected: ${why}`,
        meta: tryOf(event.attempt),
        subtask: event.subtask,
        ids: event.itemId === null ? [] : [`item ${event.itemId}`],
      };
    }
    case "dispatch_held":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)} is waiting for the ${subtaskName(event.producer).toLowerCase()}, which is with ${TO[deciders.of(event.itemId)]}`,
        meta: `reads ${event.interfaces.map((n) => nodeLabel(n)).join(", ")}`,
        subtask: event.subtask,
        ids: [`item ${event.itemId}`, event.interfaces.join(", ")],
      };
    case "dispatch_released":
      return {
        ...base,
        depth: 1,
        sentence: releasedWords(
          subtaskName(event.subtask),
          `the ${subtaskName(event.producer).toLowerCase()}`,
          event.outcome,
          TO[deciders.of(event.itemId)],
        ),
        meta: "",
        subtask: event.subtask,
        ids: [`item ${event.itemId}`],
      };
    case "design_pairs_planned": {
      const built = event.pairs.map(
        (p) =>
          `${subtaskName(p.builder)} builds the ${subtaskName(p.designer).toLowerCase()}'s design (${p.nodes.map((n) => nodeLabel(n)).join(", ")})`,
      );
      const mutual = event.mutual.map(
        (p) =>
          `${subtaskName(p.builder)} also names ${p.nodes.map((n) => nodeLabel(n)).join(", ")} of the ${subtaskName(p.designer).toLowerCase()}'s, which holds nothing`,
      );
      // A builder the plan lists before the designer whose design it may build holds nothing:
      // the page says so in the sentence, where a person reads it.
      const misordered = event.misordered.map(
        (p) =>
          `The plan lists the ${subtaskName(p.builder).toLowerCase()} before the ${subtaskName(p.designer).toLowerCase()}, whose design it may build: check the order`,
      );
      const nodesOf = event.misordered.map(
        (p) =>
          `${p.nodes.map((n) => nodeLabel(n)).join(", ")} of the ${subtaskName(p.designer).toLowerCase()}'s`,
      );
      const planned =
        event.pairs.length === 0
          ? []
          : [
              `Planned ${String(event.pairs.length)} ${event.pairs.length === 1 ? "design hand-off" : "design hand-offs"} between design tasks`,
            ];
      const details = [...built, ...mutual, ...nodesOf];
      return {
        ...base,
        depth: 0,
        sentence: [...planned, ...misordered].join(". "),
        meta: "",
        ...(details.length === 0 ? {} : { more: details.join("; "), moreLabel: "Which ones" }),
        // A plan that may hold nothing to build is said where a person reads it, never folded.
        plumbing: misordered.length === 0,
      };
    }
    case "builder_held":
      return {
        ...base,
        depth: 1,
        sentence: heldWords(
          subtaskName(event.subtask),
          subtaskName(event.designer),
          event,
          subtaskName,
          TO[deciders.of(event.itemId)],
        ),
        meta: `builds ${event.nodes.map((n) => nodeLabel(n)).join(", ")}`,
        subtask: event.subtask,
        ids: [...(event.itemId === null ? [] : [`item ${event.itemId}`]), event.nodes.join(", ")],
      };
    case "builder_released":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)} released: the ${subtaskName(event.designer).toLowerCase()}'s design was accepted`,
        meta: `builds ${event.nodes.map((n) => nodeLabel(n)).join(", ")}`,
        subtask: event.subtask,
        ids: [event.nodes.join(", ")],
      };
    case "rule_applied":
      return {
        ...base,
        depth: event.subtask === null ? 0 : 1,
        sentence: ruleRowWords(
          event.rule,
          event.subtask === null ? null : subtaskName(event.subtask).toLowerCase(),
          deciders.took(event),
        ),
        meta: "fixed rule",
        subtask: event.subtask,
        ids: [
          `rule ${event.rule}`,
          ...(event.itemId === null ? [] : [`item ${event.itemId}`]),
          event.detail,
        ],
      };
    case "decision_taken": {
      // A rule's decision is told by the rule's own row, which names what it did.
      if (deciders.told(event)) return null;
      const about =
        event.subtask === null ? "" : ` on the ${subtaskName(event.subtask).toLowerCase()}`;
      const did =
        event.verb === "approve"
          ? "to approve"
          : event.verb === "reject"
            ? "to reject"
            : event.verb === "choose"
              ? "for one of the choices offered"
              : "in words of its own";
      const by = event.resolvedBy === RULES_SIGN_AS ? "a fixed rule's" : "a person's";
      return {
        ...base,
        depth: event.subtask === null ? 0 : 1,
        sentence: `The run took ${by} decision${about}, ${did}${doesNotAct(event)}`,
        meta: event.resolvedBy === RULES_SIGN_AS ? "" : `decided by ${event.resolvedBy}`,
        subtask: event.subtask,
        ids: [`item ${event.itemId}`],
        // A part's choice is counted by the row of the release that follows it.
        plumbing: ["have", "make", "find"].includes(event.position ?? ""),
      };
    }
    case "subtask_restarted":
      return {
        ...base,
        depth: 1,
        sentence: `${subtaskName(event.subtask)} started again from its first try, by ${event.by === RULES_SIGN_AS ? "a fixed rule of the run" : "a person"}: restart ${String(event.number)}`,
        meta: event.by === RULES_SIGN_AS ? "" : `started by ${event.by}`,
        subtask: event.successor,
        ids: [`${event.subtask} is now ${event.successor}`],
      };
    case "halted":
      return {
        ...base,
        depth: 0,
        sentence: (
          HALT_SENTENCES[event.reason] ?? `Halted: ${event.reason.replace(/_/g, " ")}.`
        ).replace(/\.$/, ""),
        meta: "",
        more: event.detail,
        moreLabel: "The record's own words",
      };
    case "resumed":
      return {
        ...base,
        depth: 0,
        sentence: `The run went on again, with the ${subtaskName(event.subtask).toLowerCase()}`,
        meta: "",
      };
    case "incident":
      return {
        ...base,
        depth: 0,
        sentence: `The harness recorded an incident: ${event.cause.replace(/_/g, " ")}`,
        meta: event.subtask === null ? "" : subtaskName(event.subtask),
        more: event.detail,
        moreLabel: "The record's own words",
      };
    default:
      return null;
  }
}

/** Why a builder is held until the design it implements is accepted, in a sentence. */
function heldWords(
  builder: string,
  designer: string,
  event: Extract<RunEvent, { kind: "builder_held" }>,
  subtaskName: (id: string) => string,
  decider: string,
): string {
  const d = `the ${designer.toLowerCase()}`;
  switch (event.why) {
    case "escalated":
      return `${builder} is held until ${d}'s design is accepted: ${d} is with ${decider}`;
    case "ended_unmerged":
      return `${builder} is held for good: ${d} ended without being accepted, so there is no design to build`;
    case "designer_held":
      return `${builder} is held for good: ${d} is itself held for good, through ${(event.chain ?? []).map(subtaskName).join(", then ")}`;
    case "not_merged":
      return `${builder} is held until ${d}'s design is accepted`;
  }
}

/** Why a held dispatch was let go, or why it was never held, in a sentence. */
function releasedWords(
  subtask: string,
  producer: string,
  outcome: (typeof RELEASED_HOW)[number],
  decider: string,
): string {
  switch (outcome) {
    case "merged":
      return `${subtask} released: ${producer} was accepted`;
    case "ended_unmerged":
      return `${subtask} released: ${producer} ended without being accepted`;
    case "waits_for_closing_pass":
      return `${subtask} released: ${producer} waits for sizing's closing pass, which comes after it`;
    case "mutual_readers":
      return `${subtask} is not held: it and ${producer} read from each other, so it runs while ${producer} is with ${decider}`;
    case "producer_waits_for_reader":
      return `${subtask} released: ${producer} waits for it, so it cannot end first, and it runs without it`;
    case "producer_held_for_good":
      return `${subtask} released: ${producer} is held for good and never ends, so it runs without it`;
  }
}

/**
 * A gate stage the log entered but recorded no result for: the run stopped there, or is there
 * now. It reads as no verdict, never as a pass.
 */
function unfinishedGate(
  event: RunEvent,
  events: readonly RunEvent[],
  names: ReadonlyMap<string, string>,
): Row | null {
  if (event.kind !== "stage_entered" || event.stage !== "gate") return null;
  const answered = events.some(
    (e) =>
      e.seq > event.seq &&
      (e.kind === "gate_ran" || e.kind === "gate_skipped") &&
      e.subtask === event.subtask &&
      e.attempt === event.attempt,
  );
  if (answered) return null;
  return {
    key: String(event.seq),
    seq: event.seq,
    ts: event.ts,
    depth: 2,
    actor: GATE,
    sentence: `The physics gate began on ${tryOf(event.attempt)}; no result is recorded`,
    more: null,
    value: null,
    meta: `${names.get(event.subtask) ?? event.subtask} · ${tryOf(event.attempt)}`,
    end: { kind: "no-verdict" },
    subtask: event.subtask,
    attempt: event.attempt,
  };
}

/** Every row of a run's log, in the log's order, each design task named by its area. */
export function rowsOf(
  events: readonly RunEvent[],
  models: Models,
  checks?: readonly GateCheck[],
  /** Whether the run is going now: only then does a set-aside row say the run goes on. */
  going = false,
): readonly Row[] {
  const names = taskNames(events);
  const roles = subtaskRoles(events);
  const deciders = decidersOf(events);
  return events.flatMap((event) => {
    const row =
      rowOf(event, names, roles, models, checks, going, deciders) ??
      unfinishedGate(event, events, names);
    if (row === null) return [];
    if (event.kind !== "attempt_rejected") return [row];
    // A rejection that repeats the finding an earlier row of the same try already shows says
    // so, and does not print the text a second time.
    const earlier = events.find(
      (e) =>
        (e.kind === "review_ran" || e.kind === "gate_ran") &&
        e.seq < event.seq &&
        e.subtask === event.subtask &&
        e.attempt === event.attempt &&
        e.finding === event.finding,
    );
    if (earlier === undefined) return [row];
    const by = earlier.kind === "review_ran" ? "reviewer's" : "physics gate's";
    return [
      {
        ...row,
        sentence: `${capital(tryOf(event.attempt))} rejected on the ${by} finding above`,
      },
    ];
  });
}
