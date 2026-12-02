/**
 * A run's event log as timeline rows: a sentence first, its actor, a short meta line and a
 * trailing verdict. A design task is named by its area ("Sizing task") and a go at it is a try;
 * ids, commits and sizes are kept out of the sentence and the meta line, in the row's fold. Every sentence is built from the fields the line records and nothing else:
 * no cause, no advice, no comparison the record lacks. Lines that say nothing a person reads
 * (stage markers, token counts, worktree clean-ups) make no row.
 */
import type { RELEASED_HOW, RunEvent } from "../../api/events";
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

/** Each subtask's name as a person reads it: "Subtask 2", by the order the run planned them. */
export function subtaskNames(events: readonly RunEvent[]): ReadonlyMap<string, string> {
  const names = new Map<string, string>();
  for (const e of events)
    if (e.kind === "subtask_planned") names.set(e.subtask, `Subtask ${String(names.size + 1)}`);
  return names;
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
  return names;
}

/** Each subtask's role, as planned. */
export function subtaskRoles(events: readonly RunEvent[]): Readonly<Record<string, string>> {
  const roles: Record<string, string> = {};
  for (const e of events) if (e.kind === "subtask_planned") roles[e.subtask] = e.role;
  return roles;
}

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
function rulingWords(level: string, attempt: number, what: string): string {
  const a = tryOf(attempt);
  switch (level) {
    case "gate":
      return `The physics gate refused ${a}, so its refusal stands over the dispute of ${what}`;
    case "person":
      return `A person's choice stands: ${a} holds the value chosen for ${what}`;
    case "sizing":
      return `Sizing's value of ${what} stands over ${a}'s dispute`;
    default:
      return `The dispute of ${what} goes to a person`;
  }
}

/** A failed contract clause's ruling: the gate's, or a person's. */
function clauseWords(event: Extract<RunEvent, { kind: "contract_ruled" }>): string {
  const iface = nodeLabel(event.interface);
  if (event.quantity === null && event.level !== "gate")
    return `Interface ${iface} has no quantity, and a side is not joined to it: ruled for a person`;
  const clause =
    event.quantity === null
      ? `interface ${iface}`
      : `the agreed value ${quantityLabel(event.quantity)} on interface ${iface}`;
  return event.level === "gate"
    ? `The physics gate's refusal stands over ${clause}`
    : `${capital(clause)} failed: ruled for a person`;
}

const REJECTED_WORDS: Readonly<Record<string, string>> = {
  person: "as a person's decision ordered",
  fix_not_accepted: "the fix a person ordered was not accepted",
  closing_pass: "sizing's closing pass ended without accepting the value a person chose",
};

/** The ids a row's technical fold holds, one per line, or ``null`` when there are none. */
function technical(parts: readonly string[]): string | null {
  return parts.length === 0 ? null : parts.join("\n");
}

/** One line as a row, or ``null`` for a line no person reads as an event. */
export function rowOf(
  event: RunEvent,
  names: ReadonlyMap<string, string>,
  roles: Readonly<Record<string, string>>,
  models: Models,
  checks?: readonly GateCheck[],
  going = false,
): Row | null {
  const row = sentenceRow(event, names, roles, models, checks, going);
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
        sentence: going
          ? "Set aside for a person to decide. The run goes on with the other design tasks."
          : "Set aside for a person to decide.",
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
        sentence: rulingWords(event.level, event.attempt, named(event.quantity, event.node)),
        meta: `${subtaskName(event.subtask)} · ${tryOf(event.attempt)} · sizing's value from revision ${String(event.heldRevision)}`,
        subtask: event.subtask,
        attempt: event.attempt,
      };
    case "contract_ruled":
      return {
        ...base,
        depth: 0,
        sentence: clauseWords(event),
        meta: `contract · ${String(event.failing)} failing ${event.failing === 1 ? "node" : "nodes"}`,
      };
    case "contract_item_raised":
      return {
        ...base,
        depth: 0,
        sentence: "A failed contract between design areas was sent to a person",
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
            : `${subtaskName(event.subtask)} reopened for ${tryOf(event.attempt)}, as a person's choice ordered; its earlier accepted try stays on the record`,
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
        sentence: `A person's sign-off was asked for ${event.raised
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
          "No follow-up is owed before the whole-design check; the run waits for a person's sign-off",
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
      const why = REJECTED_WORDS[event.by] ?? event.by;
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
        sentence: `${subtaskName(event.subtask)} is waiting for the ${subtaskName(event.producer).toLowerCase()}, which is with a person`,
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
): string {
  const d = `the ${designer.toLowerCase()}`;
  switch (event.why) {
    case "escalated":
      return `${builder} is held until ${d}'s design is accepted: ${d} is with a person`;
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
): string {
  switch (outcome) {
    case "merged":
      return `${subtask} released: ${producer} was accepted`;
    case "ended_unmerged":
      return `${subtask} released: ${producer} ended without being accepted`;
    case "waits_for_closing_pass":
      return `${subtask} released: ${producer} waits for sizing's closing pass, which comes after it`;
    case "mutual_readers":
      return `${subtask} is not held: it and ${producer} read from each other, so it runs while ${producer} is with a person`;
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
  return events.flatMap((event) => {
    const row =
      rowOf(event, names, roles, models, checks, going) ?? unfinishedGate(event, events, names);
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
