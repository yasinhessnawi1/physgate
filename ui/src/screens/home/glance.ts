/**
 * What the run overview draws, read from the run's own records and nothing else: the headline
 * figures, the design areas and how they connect, and which simulation is the one key result.
 * Each is a view over records the other screens show in full; nothing here is a new measurement.
 *
 * - Parts: the last release of the plan's parts, by the choice that released each (make, find,
 *   have). "Find" is what the plan calls buying.
 * - Checks: the one tally of gate outcomes (``tallyOfChecks``). A pass that looked at nothing is
 *   not counted as a check passed; it is neither a pass nor a failure on a real value.
 * - Design tasks and tries: the ledger's subtasks and the attempts its latest line counts.
 * - Time: from the log's first line to its last.
 * - Design areas: one box per role the plan assigned. Its colour is how its subtasks ended, the
 *   first that holds of: set aside for a person, running, attempted and not merged, not started;
 *   else merged. Merged is the design being accepted into the run; whether the area also
 *   declared itself complete is the timeline's to show.
 * - Links: each contract pair the plan made (producer to consumer, by the agreed values it
 *   carries), and each module the completing subtask declared, into that subtask's area. Two
 *   areas that each give the other values are one link with both ends arrowed.
 * - The completing area (the one whose subtask declares the design complete) is drawn last.
 */
import type { ContractPair, RunEvent } from "../../api/events";
import type { LedgerLine } from "../../api/records";
import type { AttemptRecords, SeriesListing } from "../../api/series";
import { type TallyCounts, tallyOfChecks } from "../../design/tally";
import type { Verdict } from "../../design/components/verdict/verdict";
import { quantityLabel } from "../../words/humanise";
import { latestLines, type StripCell, type StripState } from "./strip";

/** How a design area's work ended, from its subtasks' states. */
export type ModuleState = StripState;

/** The order in which a subtask's state decides its area's: the first found wins. */
const AREA_ORDER: readonly ModuleState[] = ["set-aside", "running", "tried", "not-started"];

export interface Area {
  /** The role the plan assigned: one box per role. */
  readonly role: string;
  readonly subtasks: readonly string[];
  readonly state: ModuleState;
}

export interface AreaLink {
  readonly from: string;
  readonly to: string;
  /** What the link carries, in words, both ways. */
  readonly carries: readonly string[];
  /** Values go both ways: ``to`` gives ``from`` values too. */
  readonly both: boolean;
}

export interface AreaMap {
  readonly areas: readonly Area[];
  readonly links: readonly AreaLink[];
  /** The area whose subtask declares the design complete, drawn last; ``null`` when none. */
  readonly last: string | null;
}

/** An interface's key in words, its first segment dropped when it names the producing area. */
export function interfaceWords(key: string, producer: string): string {
  const [first = "", ...rest] = key.split(".");
  return quantityLabel(first === producer && rest.length > 0 ? rest.join(".") : key);
}

/**
 * The design areas and their links. ``cells`` is the strip of the run's subtasks; a subtask the
 * plan names but the ledger does not yet hold is not started. A contract pair names modules: a
 * module that is no planned role is still drawn, as not started.
 */
export function areaMap(events: readonly RunEvent[], cells: readonly StripCell[]): AreaMap {
  const roles: string[] = [];
  const subtasksOf = new Map<string, string[]>();
  const roleOf = new Map<string, string>();
  const addRole = (role: string) => {
    if (!subtasksOf.has(role)) {
      roles.push(role);
      subtasksOf.set(role, []);
    }
  };
  for (const event of events)
    if (event.kind === "subtask_planned") {
      addRole(event.role);
      roleOf.set(event.subtask, event.role);
      const list = subtasksOf.get(event.role);
      if (list !== undefined && !list.includes(event.subtask)) list.push(event.subtask);
    }
  const pairs: ContractPair[] = events.flatMap((e) =>
    e.kind === "contract_pairs_planned" ? [...e.pairs] : [],
  );
  for (const pair of pairs) {
    addRole(pair.producer);
    addRole(pair.consumer);
  }
  const stateOf = new Map(cells.map((c) => [c.subtask, c.state] as const));
  const areas = roles.map((role): Area => {
    const subtasks = subtasksOf.get(role) ?? [];
    const states = subtasks.map((s) => stateOf.get(s) ?? "not-started");
    const state =
      states.length === 0
        ? "not-started"
        : (AREA_ORDER.find((s) => states.includes(s)) ?? "merged");
    return { role, subtasks, state };
  });
  const links = new Map<string, { from: string; to: string; carries: string[]; both: boolean }>();
  const link = (from: string, to: string, carries: readonly string[]) => {
    if (from === to) return;
    const back = links.get(`${to}>${from}`);
    const found = back ?? links.get(`${from}>${to}`) ?? { from, to, carries: [], both: false };
    if (back !== undefined) found.both = true;
    for (const c of carries) if (!found.carries.includes(c)) found.carries.push(c);
    links.set(`${found.from}>${found.to}`, found);
  };
  for (const pair of pairs)
    link(
      pair.producer,
      pair.consumer,
      pair.interfaces.map((i) => interfaceWords(i, pair.producer)),
    );
  for (const event of events)
    if (event.kind === "completion_declared") {
      const into = roleOf.get(event.subtask);
      if (into === undefined) continue;
      for (const module of event.modules) {
        const from = roleOf.get(module);
        if (from !== undefined) link(from, into, []);
      }
    }
  let last: string | null = null;
  for (const event of events)
    if (event.kind === "completion_declared") last = roleOf.get(event.subtask) ?? last;
  return { areas, links: [...links.values()], last };
}

export interface PartCounts {
  readonly total: number;
  readonly make: number;
  readonly buy: number;
  readonly have: number;
}

/** The plan's parts by the choice of its last release; ``null`` when no release is recorded. */
export function partCounts(events: readonly RunEvent[]): PartCounts | null {
  const last = events.findLast((e) => e.kind === "parts_released");
  if (last?.kind !== "parts_released") return null;
  const count = (choice: string) => last.choices.filter((c) => c.choice === choice).length;
  return {
    total: last.choices.length,
    make: count("make"),
    buy: count("find"),
    have: count("have"),
  };
}

export interface CheckCounts {
  /** Passes on a real value: a pass that looked at nothing is not one. */
  readonly passed: number;
  readonly failed: number;
  readonly warned: number;
  readonly notChecked: number;
}

/** The gate's records as the one tally counts them, with passes over nothing left out. */
export function checkCounts(
  checks: Iterable<{ readonly outcome: Verdict; readonly evaluated: number | null }>,
): CheckCounts {
  const tally: TallyCounts = tallyOfChecks(checks);
  return {
    passed: tally.pass - (tally.overNothing ?? 0),
    failed: tally.fail,
    warned: tally.warn,
    notChecked: tally.unchecked,
  };
}

export interface Work {
  readonly tasks: number;
  readonly tries: number;
}

/** The ledger's subtasks, and the attempts their latest lines count. */
export function workOf(lines: readonly LedgerLine[]): Work {
  const latest = latestLines(lines);
  return { tasks: latest.length, tries: latest.reduce((sum, line) => sum + line.attempts, 0) };
}

/** From the log's first line to its last, in ms; ``null`` with fewer than two times read. */
export function spanOf(events: readonly RunEvent[]): number | null {
  const times = events.map((e) => Date.parse(e.ts)).filter((t) => Number.isFinite(t));
  if (times.length < 2) return null;
  return Math.max(...times) - Math.min(...times);
}

/** The role whose subtask the plan made the one that declares the design complete. */
export function completingRole(events: readonly RunEvent[]): string | null {
  const roleOf = new Map<string, string>();
  for (const e of events) if (e.kind === "subtask_planned") roleOf.set(e.subtask, e.role);
  const declared = events.find((e) => e.kind === "completion_declared");
  return declared?.kind === "completion_declared" ? (roleOf.get(declared.subtask) ?? null) : null;
}

export interface KeyAttempt {
  readonly subtask: string;
  readonly attempt: number;
}

/**
 * The attempt whose simulations show the whole design: the merged attempt of the subtask the
 * completing role owns (the last one listed), when it sealed any record. ``null`` otherwise.
 */
export function keyAttempt(listing: SeriesListing, role: string | null): KeyAttempt | null {
  if (role === null) return null;
  const found = listing.attempts.findLast(
    (a) => a.kind === "attempt" && a.merged && a.ownerRole === role && a.records.length > 0,
  );
  return found?.kind === "attempt" ? { subtask: found.subtaskId, attempt: found.attempt } : null;
}

/**
 * The record shown as the key result, from the attempt's records: the first on a time axis
 * whose id says it is the nominal case, else the first on a time axis. ``null`` when the attempt
 * sealed none that is shown.
 */
export function keyRecord(records: AttemptRecords): string | null {
  const timed = records.records.flatMap((r) =>
    r.kind === "shown" && r.axis === "time" ? [r.recordId] : [],
  );
  return timed.find((id) => /(^|_)nominal(_|$)/.test(id)) ?? timed[0] ?? null;
}

/** The trace drawn for the key result: the one named "tilt", else the first. */
export function keyTrace<T extends { readonly name: string }>(traces: readonly T[]): T | null {
  return traces.find((t) => t.name === "tilt") ?? traces[0] ?? null;
}
