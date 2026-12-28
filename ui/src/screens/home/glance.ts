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
 *   first that holds of: set aside for a person, running, rejected by a person (an escalation a
 *   person decided against) or by a fixed rule, attempted and not merged, not started, accepted by
 *   a fixed rule although no review passed it; else merged. A task started again stands as the one
 *   that took its place. A merged area is built; in a run whose completing subtask declared modules
 *   complete, a built area it did not declare (``module_completed`` names none of its subtasks)
 *   is "built, not declared complete", with the reason the run's status gives for it; one that no
 *   review passed either says both.
 * - The whole robot: the completing area's merged simulations of the built design (a record not
 *   in a what-if group), those that push the robot when any does, counted as falling when the
 *   tilt passes the stop angle the design graph records.
 * - Links: each contract pair the plan made (producer to consumer, by the agreed values it
 *   carries), and each module the completing subtask declared, into that subtask's area. Two
 *   areas that each give the other values are one link with both ends arrowed.
 * - The completing area (the one whose subtask declares the design complete) is drawn last.
 */
import { type ContractPair, type RunEvent, successors } from "../../api/events";
import type { LedgerLine } from "../../api/records";
import type { ModuleCompletion } from "../../api/run";
import type { AttemptRecords, SeriesListing, ShownRecord } from "../../api/series";
import { type TallyCounts, tallyOfChecks } from "../../design/tally";
import type { Verdict } from "../../design/components/verdict/verdict";
import { quantityLabel } from "../../words/humanise";
import { latestLines, type StripCell, type StripState } from "./strip";

/** How a design area's work ended, from its subtasks' states and the run's declaration. */
export type ModuleState = StripState | "built-not-declared" | "unapproved-not-declared";

/** Whether a state is of a built area that the whole robot's task did not declare complete. */
export function undeclared(state: ModuleState): boolean {
  return state === "built-not-declared" || state === "unapproved-not-declared";
}

/** The order in which a subtask's state decides its area's: the first found wins. */
const AREA_ORDER: readonly StripState[] = [
  "set-aside",
  "running",
  "rejected",
  "rejected-by-rule",
  "tried",
  "not-started",
  "merged-unapproved",
];

export interface Area {
  /** The role the plan assigned: one box per role. */
  readonly role: string;
  readonly subtasks: readonly string[];
  readonly state: ModuleState;
  /** Why a built area was not declared complete, as the run's status gives it; else ``null``. */
  readonly reason: string | null;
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
export function areaMap(
  events: readonly RunEvent[],
  cells: readonly StripCell[],
  completion: readonly ModuleCompletion[] = [],
): AreaMap {
  const roles: string[] = [];
  const subtasksOf = new Map<string, string[]>();
  const roleOf = new Map<string, string>();
  const addRole = (role: string) => {
    if (!subtasksOf.has(role)) {
      roles.push(role);
      subtasksOf.set(role, []);
    }
  };
  const next = successors(events);
  for (const event of events)
    if (event.kind === "subtask_planned") {
      addRole(event.role);
      let subtask = event.subtask;
      roleOf.set(subtask, event.role);
      for (let to = next.get(subtask); to !== undefined && !roleOf.has(to); to = next.get(to)) {
        roleOf.set(to, event.role);
        subtask = to;
      }
      const list = subtasksOf.get(event.role);
      if (list !== undefined && !list.includes(subtask)) list.push(subtask);
    }
  const pairs: ContractPair[] = events.flatMap((e) =>
    e.kind === "contract_pairs_planned" ? [...e.pairs] : [],
  );
  for (const pair of pairs) {
    addRole(pair.producer);
    addRole(pair.consumer);
  }
  const stateOf = new Map(cells.map((c) => [c.subtask, c.state] as const));
  const declarer = events.find((e) => e.kind === "completion_declared");
  const completingRole =
    declarer?.kind === "completion_declared" ? (roleOf.get(declarer.subtask) ?? null) : null;
  const completed = new Set(
    events.flatMap((e) => (e.kind === "module_completed" ? [e.subtask] : [])),
  );
  const openOf = new Map(completion.map((m) => [m.subtask, m.open] as const));
  const areas = roles.map((role): Area => {
    const subtasks = subtasksOf.get(role) ?? [];
    const states = subtasks.map((s) => stateOf.get(s) ?? "not-started");
    const built =
      states.length === 0
        ? "not-started"
        : (AREA_ORDER.find((s) => states.includes(s)) ?? "merged");
    const open =
      (built === "merged" || built === "merged-unapproved") &&
      completingRole !== null &&
      role !== completingRole &&
      !subtasks.some((s) => completed.has(s));
    if (!open) return { role, subtasks, state: built, reason: null };
    const reasons = subtasks.flatMap((s) => (openOf.get(s) ?? []).map((o) => o.reason));
    return {
      role,
      subtasks,
      state: built === "merged" ? "built-not-declared" : "unapproved-not-declared",
      reason: reasons.length === 0 ? null : [...new Set(reasons)].join("; "),
    };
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

/** How many areas are built and not declared complete, approved by a reviewer or not. */
export function notDeclared(map: AreaMap): number {
  return map.areas.filter((a) => undeclared(a.state)).length;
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

/** A record of a what-if: its group says so. The built design's records are every other. */
export function isWhatIf(record: { readonly group: string | null }): boolean {
  return record.group !== null && /(^|_)what_?if(_|$)/i.test(record.group);
}

/** A record that pushes the robot: one of its inputs is named for a push. */
export function isPushed(record: { readonly inputs: readonly (readonly [string, unknown])[] }) {
  return record.inputs.some(([name]) => /push/i.test(name));
}

const NOMINAL = /(^|_)nominal(_|$)/;

/**
 * The record shown as the key result, from the attempt's records on a time axis: of the built
 * design's (else of all), the first that pushes the robot in the nominal case, else the first
 * nominal one, else the first. ``null`` when the attempt sealed none that is shown.
 */
export function keyRecord(records: AttemptRecords): string | null {
  const timed = records.records.flatMap((r) =>
    r.kind === "shown" && r.axis === "time" ? [r] : [],
  );
  const built = timed.filter((r) => !isWhatIf(r));
  const pool = built.length > 0 ? built : timed;
  return (
    (
      pool.find((r) => isPushed(r) && NOMINAL.test(r.recordId)) ??
      pool.find((r) => NOMINAL.test(r.recordId)) ??
      pool[0]
    )?.recordId ?? null
  );
}

/** The stop angle the design graph records (a quantity named ``stop_angle`` in rad); or none. */
export function stopAngle(
  nodes: readonly {
    readonly quantities: readonly (readonly [
      string,
      { readonly value: unknown; readonly unit: string },
    ])[];
  }[],
): number | null {
  for (const node of nodes)
    for (const [name, q] of node.quantities)
      if (name === "stop_angle" && q.unit === "rad" && typeof q.value === "number") return q.value;
  return null;
}

export interface Falls {
  /** How many of the judged simulations pass the stop angle. */
  readonly falls: number;
  readonly of: number;
  /** Whether the judged ones are the pushed ones. */
  readonly pushed: boolean;
  /** The first that falls, to open; ``null`` when none does. */
  readonly first: string | null;
}

/**
 * The whole robot's simulations of the built design, judged against ``stop``: the pushed ones
 * when any is pushed, else every one with a tilt. A record falls when its tilt, at its largest
 * either way, reaches the stop angle. ``null`` when none has a tilt to judge.
 */
export function fallsOf(records: AttemptRecords, stop: number): Falls | null {
  const tilted = records.records.flatMap((r) =>
    r.kind === "shown" && !isWhatIf(r) ? tiltOf(r) : [],
  );
  const pushed = tilted.filter((t) => isPushed(t.record));
  const judged = pushed.length > 0 ? pushed : tilted;
  if (judged.length === 0) return null;
  const falling = judged.filter((t) => t.most >= stop);
  return {
    falls: falling.length,
    of: judged.length,
    pushed: pushed.length > 0,
    first: falling[0]?.record.recordId ?? null,
  };
}

function tiltOf(record: ShownRecord): { record: ShownRecord; most: number }[] {
  const tilt = record.traces.find((t) => t.name === "tilt" && t.unit === "rad");
  if (tilt === undefined) return [];
  const most = Math.max(Math.abs(Number(tilt.largest)), Math.abs(Number(tilt.smallest)));
  return Number.isFinite(most) ? [{ record, most }] : [];
}

/** The trace drawn for the key result: the one named "tilt", else the first. */
export function keyTrace<T extends { readonly name: string }>(traces: readonly T[]): T | null {
  return traces.find((t) => t.name === "tilt") ?? traces[0] ?? null;
}
