/**
 * What the Simulation screen shows, worked out from the server's answers and nothing else: its
 * design areas, which attempt and record it opens on, each attempt's tag, the picker's groups,
 * and each record's plots.
 *
 * The design is the last merged try of a module, and a module started again is the one that took
 * its place: the screen opens there, and says so of any other try it shows.
 *
 * Nothing here computes over a record's samples. A plot is the sealed columns as they are, split
 * by unit and in recorded order; its summary is the server's summary of the same columns.
 */
import type { RunEvent } from "../../api/events";
import type { RunStatus } from "../../api/run";
import {
  type AttemptRecord,
  type ColumnSummary,
  type ListedAttempt,
  LOOP_MAGNITUDE,
  LOOP_PHASE,
  type RecordSamples,
  type SeriesListing,
  type ShownRecord,
  type Column,
} from "../../api/series";
import type { PlotSpec } from "../../design/components/plot/Plot";
import type { Source } from "../../design/components/data/source";
import {
  againstWords,
  type AttemptTag,
  AREA_WORDS,
  areaLabel,
  groupLabel,
  joinedLabels,
  plotSummary,
  SERIES_COPY,
  traceLabel,
} from "../../words/series";
import { phaseOf } from "../../words/standing";
import { stoppedByLimit } from "../run-records/ledgerRows";

/** The most traces one plot holds; more of one unit are split across plots in recorded order. */
export const MAX_TRACES = 6;

/** The attempts the listing could read, in the order their first session ended. */
export function readAttempts(listing: SeriesListing): readonly ListedAttempt[] {
  return listing.attempts.filter((a): a is ListedAttempt => a.kind === "attempt");
}

/** Each subtask, in the order its first attempt is listed, with its attempts in that order. */
export function subtasksOf(listing: SeriesListing): readonly SubtaskAttempts[] {
  const found = new Map<string, ListedAttempt[]>();
  for (const attempt of readAttempts(listing)) {
    const kept = found.get(attempt.subtaskId);
    if (kept === undefined) found.set(attempt.subtaskId, [attempt]);
    else kept.push(attempt);
  }
  return [...found].map(([subtaskId, attempts]) => ({ subtaskId, attempts }));
}

function sealedAny(attempt: ListedAttempt): boolean {
  return attempt.records.length > 0;
}

/** A subtask and its attempts, in the order the listing gives them. */
export interface SubtaskAttempts {
  readonly subtaskId: string;
  readonly attempts: readonly ListedAttempt[];
}

/** A design area: the subtasks planned for one role, and the words its tab is named by. */
export interface Area {
  readonly role: string | null;
  readonly label: string;
  readonly subtasks: readonly SubtaskAttempts[];
  /** Whether any attempt of any of its subtasks sealed a record. */
  readonly recorded: boolean;
}

/** Where a role's tab stands: the named areas in their order, every other role after them. */
function areaRank(role: string | null): number {
  const order = Object.keys(AREA_WORDS);
  const at = role === null ? -1 : order.indexOf(role);
  return at === -1 ? order.length : at;
}

/**
 * The run's design areas, one per role its subtasks were planned for: the whole robot first, then
 * control, firmware, sizing, mechanical and electrical, then any other role in the order the
 * listing first names it. Each holds its subtasks in listing order.
 */
export function areasOf(listing: SeriesListing): readonly Area[] {
  const found = new Map<string | null, SubtaskAttempts[]>();
  for (const subtask of subtasksOf(listing)) {
    const role = subtask.attempts[0]?.ownerRole ?? null;
    const kept = found.get(role);
    if (kept === undefined) found.set(role, [subtask]);
    else kept.push(subtask);
  }
  return [...found]
    .map(([role, subtasks]) => ({
      role,
      label: areaLabel(role),
      subtasks,
      recorded: subtasks.some((s) => s.attempts.some(sealedAny)),
    }))
    .sort((a, b) => areaRank(a.role) - areaRank(b.role));
}

/** The area a subtask is planned for. */
export function areaOf(areas: readonly Area[], subtaskId: string): Area | undefined {
  return areas.find((a) => a.subtasks.some((s) => s.subtaskId === subtaskId));
}

/**
 * The subtask an area opens on: its first that sealed a record and merged, or else its latest
 * that sealed one (a module started again is listed after the one it replaced), or its first.
 */
export function openingSubtask(area: Area): SubtaskAttempts | undefined {
  const recorded = area.subtasks.filter((s) => s.attempts.some(sealedAny));
  return (
    recorded.find((s) => s.attempts.some((a) => a.merged)) ?? recorded.at(-1) ?? area.subtasks[0]
  );
}

function latestOf(attempts: readonly ListedAttempt[]): ListedAttempt | undefined {
  return attempts.reduce<ListedAttempt | undefined>(
    (latest, a) => (latest === undefined || a.attempt > latest.attempt ? a : latest),
    undefined,
  );
}

/** The last merged attempt of a subtask, the one in the design, or else its latest. */
export function openingAttempt(attempts: readonly ListedAttempt[]): ListedAttempt | undefined {
  return latestOf(attempts.filter((a) => a.merged)) ?? latestOf(attempts);
}

export interface Choice {
  readonly attempt: ListedAttempt;
  /** The record the address names, or ``null`` to open the attempt's first. */
  readonly record: string | null;
}

/**
 * What the screen opens on. A choice the address makes always wins; with none, the first area in
 * the tabs' order that sealed a record, at the subtask and the attempt the area opens on.
 */
export function chooseView(listing: SeriesListing, query: URLSearchParams): Choice | null {
  const subtasks = subtasksOf(listing);
  const wanted = query.get("subtask");
  const firstRecorded = areasOf(listing).find((a) => a.recorded);
  const subtask =
    subtasks.find((s) => s.subtaskId === wanted) ??
    (firstRecorded === undefined ? undefined : openingSubtask(firstRecorded)) ??
    subtasks[0];
  if (subtask === undefined) return null;
  const n = Number(query.get("attempt"));
  const attempt =
    (subtask.subtaskId === wanted ? subtask.attempts.find((a) => a.attempt === n) : undefined) ??
    openingAttempt(subtask.attempts);
  if (attempt === undefined) return null;
  return { attempt, record: query.get("record") };
}

/** What a subtask's latest attempt waits for, where it is neither worked on nor over. */
export type Wait = "set-aside" | "waiting-limit";

/**
 * What a subtask waits for: the decision on its item, put up and not taken in a run where one
 * still acts, or the usage limit the run stopped on while at it. ``null`` where it waits for none.
 */
export function waitOf(
  subtask: string,
  events: readonly RunEvent[],
  status: RunStatus | null,
): Wait | null {
  if (status === null || phaseOf(status) === "done") return null;
  if (stoppedByLimit(events, status)?.subtask === subtask) return "waiting-limit";
  const item = events.findLast((e) => e.kind === "escalated" && e.subtask === subtask);
  if (item?.kind !== "escalated" || status.acts === false) return null;
  const taken = events.some((e) => e.kind === "decision_taken" && e.itemId === item.itemId);
  return taken ? null : "set-aside";
}

/**
 * An attempt's tag, each from a line of the run's log: merged, or merged and then replaced by a
 * later merge of its subtask; refused before the gate, when its change check refused it and no
 * gate record names its quantities; for the latest one, what it waits for; not merged, when a
 * reviewer rejected it or a later attempt of its subtask exists; in progress while the run is;
 * not merged once the run has ended.
 */
export function attemptTag(
  attempt: ListedAttempt,
  siblings: readonly ListedAttempt[],
  runGoing: boolean,
  wait: Wait | null = null,
): AttemptTag {
  if (attempt.merged)
    return siblings.some((a) => a.merged && a.attempt > attempt.attempt)
      ? "merged-earlier"
      : "merged";
  const gateRan = attempt.checks.some(
    (c) =>
      c.kind === "check" &&
      (typeof c.gate !== "string" || c.gate === "not_named" || c.gate === "unmatched"),
  );
  if (attempt.refusedBy !== null && !gateRan) return "refused-before-gate";
  if (siblings.some((a) => a.attempt > attempt.attempt)) return "not-merged";
  if (wait !== null) return wait;
  if (attempt.rejected) return "not-merged";
  return runGoing ? "in-progress" : "not-merged";
}

/** One of the picker's groups: its label, and its records in the order the server sent them. */
export interface RecordGroup {
  readonly key: string;
  readonly label: string;
  readonly records: readonly AttemptRecord[];
}

/**
 * The picker's groups of an attempt's records: the role's own groups, in first-seen order, with
 * "Not grouped" for a record the role gave none; then every record that is not shown (refused
 * on its seal, held as unreadable, or not readable here), whose group the screen cannot know.
 */
export function groupsOf(records: readonly AttemptRecord[]): readonly RecordGroup[] {
  const found = new Map<string, { label: string; records: AttemptRecord[] }>();
  const notShown: AttemptRecord[] = [];
  for (const record of records) {
    if (record.kind !== "shown") {
      notShown.push(record);
      continue;
    }
    const key = record.group === null ? "" : `group:${record.group}`;
    const kept = found.get(key);
    if (kept === undefined) found.set(key, { label: groupLabel(record.group), records: [record] });
    else kept.records.push(record);
  }
  const groups: RecordGroup[] = [...found].map(([key, g]) => ({ key, ...g }));
  if (notShown.length > 0)
    groups.push({ key: "not-shown", label: SERIES_COPY.notShownGroup, records: notShown });
  return groups;
}

/** One plot of a record, ready for its frame: what it is called, what it draws, its summary. */
export interface PlotPlan {
  readonly key: string;
  readonly title: string;
  readonly subtitle: string;
  /** Each trace's label, for the frame's legend. */
  readonly legend: readonly string[];
  readonly summary: string;
  /** The server's summary of each trace the plot draws, in its order. */
  readonly columns: readonly ColumnSummary[];
  /** Why a scale is linear where a log scale was the rule, or ``null``. */
  readonly note: string | null;
  readonly spec: PlotSpec;
}

/** Raised when a record's sealed columns are not the columns its summary describes. */
export class SamplesMismatchError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SamplesMismatchError";
  }
}

function allAbove(values: readonly number[]): boolean {
  return values.every((v) => v > 0);
}

/** ``items`` in runs of at most ``size``, in order. */
function chunks<T>(items: readonly T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
  return out;
}

function plan(
  key: string,
  traces: readonly Column[],
  summaries: readonly ColumnSummary[],
  x: Column,
  xSummary: ColumnSummary,
  xScale: "linear" | "log",
  yScale: "linear" | "log",
  note: string | null,
  source: Source,
): PlotPlan {
  const names = traces.map((t) => t.name);
  const unit = traces[0]?.unit ?? "";
  const title = joinedLabels(names);
  return {
    key,
    title,
    subtitle: againstWords(names, x.name),
    legend: names.map(traceLabel),
    summary: plotSummary(summaries, xSummary),
    columns: summaries,
    note,
    spec: {
      title,
      x: { label: traceLabel(x.name), unit: x.unit, scale: xScale },
      xValues: x.values,
      y: { label: title, unit, scale: yScale },
      series: traces.map((t) => ({ label: traceLabel(t.name), unit: t.unit, y: t.values })),
      source,
    },
  };
}

/**
 * A record's plots: a loop's magnitude and phase on a log frequency axis; every other trace in
 * one plot per unit (split past ``MAX_TRACES``, in recorded order), on a log axis for a
 * frequency record. A log axis is used only where every value on it is above zero; elsewhere the
 * scale is linear and the plot says why.
 */
export function plotsOf(record: ShownRecord, samples: RecordSamples, source: Source): PlotPlan[] {
  if (
    samples.axis !== record.axis ||
    samples.x.name !== record.x.name ||
    samples.x.unit !== record.x.unit ||
    samples.traces.length !== record.traces.length ||
    samples.traces.some((t, i) => {
      const summary = record.traces[i];
      return summary === undefined || t.name !== summary.name || t.unit !== summary.unit;
    })
  )
    throw new SamplesMismatchError("the record's columns are not the ones its summary describes");
  const summaryOf = (t: Column): ColumnSummary => {
    const found = record.traces.find((s) => s.name === t.name);
    if (found === undefined) throw new SamplesMismatchError(`no summary of ${t.name}`);
    return found;
  };
  const frequency = record.axis === "frequency";
  const xLog = frequency && allAbove(samples.x.values);
  const xNote = frequency && !xLog ? SERIES_COPY.linearFrequency : null;
  const xScale = xLog ? "log" : "linear";
  const plans: PlotPlan[] = [];
  let rest = samples.traces;
  if (record.loop) {
    const magnitude = samples.traces.find((t) => t.name === LOOP_MAGNITUDE);
    const phase = samples.traces.find((t) => t.name === LOOP_PHASE);
    if (magnitude !== undefined && phase !== undefined) {
      const yLog = allAbove(magnitude.values);
      plans.push(
        plan(
          "loop-magnitude",
          [magnitude],
          [summaryOf(magnitude)],
          samples.x,
          record.x,
          xScale,
          yLog ? "log" : "linear",
          [xNote, yLog ? null : SERIES_COPY.linearMagnitude].filter((n) => n !== null).join(" ") ||
            null,
          source,
        ),
        plan(
          "loop-phase",
          [phase],
          [summaryOf(phase)],
          samples.x,
          record.x,
          xScale,
          "linear",
          xNote,
          source,
        ),
      );
      rest = samples.traces.filter((t) => t !== magnitude && t !== phase);
    }
  }
  const units: string[] = [];
  for (const t of rest) if (!units.includes(t.unit)) units.push(t.unit);
  for (const unit of units) {
    const ofUnit = rest.filter((t) => t.unit === unit);
    chunks(ofUnit, MAX_TRACES).forEach((part, i) => {
      plans.push(
        plan(
          `${unit}#${String(i)}`,
          part,
          part.map(summaryOf),
          samples.x,
          record.x,
          xScale,
          "linear",
          xNote,
          source,
        ),
      );
    });
  }
  return plans;
}
