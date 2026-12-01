/**
 * A what-if of a run's exported design, as the server sends it, with a guard for each answer.
 *
 * Two reads, and neither writes. The form says whether an export lies beside the run and, if one
 * does, the closed list of parameters that may be changed. One what-if is the model computed once
 * as exported (the base) and once with the changes the path names.
 *
 * **A what-if is held to its label.** The server writes one fixed label on every what-if. An
 * answer under another label, or in another format, is refused whole: nothing of it is drawn.
 *
 * **The base is held to the what-if.** The two are drawn in one plot per trace, so the base's
 * traces must be the what-if's by name, by unit and in order, each with one value per x.
 *
 * **A typed value is sent as typed.** The path carries the person's own numeral, checked only
 * to be a decimal number the path can carry; the server judges everything else and says why.
 */
import { requireQuantity, type Quantity } from "../design/quantity";
import { count, flag, list, object, oneOf, text } from "./check";
import { ShapeError } from "./client";
import { type Column, column } from "./series";

/** The label every what-if carries, exactly as the server writes it. */
export const WHAT_IF_LABEL =
  "WHAT-IF: a harness model run again with changed parameters. Not a result of the design, and not a record of the run.";

/** The marker of the one what-if record this page draws. A later shape is refused. */
export const WHAT_IF_FORMAT = "whatif_whole_design.v1";

/** The form: whether the run has an export, and what may be changed. */
export function formRoute(base: string): string {
  return `${base}/what-if`;
}

/** One what-if, its changes as one path segment. */
export function whatIfRoute(base: string, segment: string): string {
  return `${formRoute(base)}/${encodeURIComponent(segment)}`;
}

// -- the changes of one what-if --------------------------------------------------------------------

/** A parameter's name, by the route's own pattern. */
const NAME = /^[a-z][a-z0-9_]{0,63}$/;

/** A decimal number the route's path segment carries, by the route's own pattern. */
const NUMBER = /^[+-]?(?:[0-9]{1,18}(?:\.[0-9]{0,18})?|\.[0-9]{1,18})(?:[eE][+-]?[0-9]{1,3})?$/;

/** Whether ``typed`` is a decimal number the path can carry: `-1.2`, `0.045`, `1e-3`. */
export function carriesNumber(typed: string): boolean {
  return NUMBER.test(typed);
}

/** One change: a parameter's name and its new value as typed, in the parameter's own unit. */
export interface Change {
  readonly name: string;
  readonly value: string;
}

/** Raised for changes the path cannot carry: nothing is asked of the server. */
export class ChangesError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ChangesError";
  }
}

/**
 * The changes as the one path segment the route reads: `name=value,name=value`, in the order
 * given, each value as typed. Refuses no change, more than ``most``, a name twice, a name that is
 * no parameter's, and a value that is no decimal number.
 */
export function changesSegment(changes: readonly Change[], most: number): string {
  if (changes.length === 0) throw new ChangesError("a what-if changes at least one parameter");
  if (changes.length > most)
    throw new ChangesError(`a what-if changes at most ${String(most)} parameters`);
  const names = new Set<string>();
  for (const change of changes) {
    if (!NAME.test(change.name)) throw new ChangesError(`${change.name} is no parameter's name`);
    if (names.has(change.name)) throw new ChangesError(`${change.name} is changed twice`);
    names.add(change.name);
    if (!carriesNumber(change.value))
      throw new ChangesError(`the new value of ${change.name} is not a decimal number`);
  }
  return changes.map((change) => `${change.name}=${change.value}`).join(",");
}

// -- shared checks -----------------------------------------------------------------------------------

/** A value with its unit, or the answer is refused. */
function quantity(raw: unknown, what: string): Quantity {
  const given = object(raw, what);
  try {
    return requireQuantity({ value: given.value, unit: given.unit });
  } catch {
    throw new ShapeError(what);
  }
}

function label(raw: unknown): string {
  if (raw !== WHAT_IF_LABEL)
    throw new ShapeError("a what-if under the one label a what-if carries");
  return WHAT_IF_LABEL;
}

function sentence(raw: unknown, what: string): string {
  const found = text(raw, what);
  if (found.trim() === "") throw new ShapeError(what);
  return found;
}

/** The commit the exported law was read at: where every figure of the what-if comes from. */
function lawCommit(raw: unknown): string {
  const source = object(raw, "a what-if's source");
  const record = object(source.export_record, "the export's record");
  return sentence(record.law_commit, "the commit the exported law was read at");
}

// -- the form ----------------------------------------------------------------------------------------

/** The two kinds of parameter the model has: the exported law's, and the plant's. */
export const PARAMETER_GROUPS = ["law", "plant"] as const;
export type ParameterGroup = (typeof PARAMETER_GROUPS)[number];

/** One parameter that may be changed: its value as exported, and its domain in the server's words. */
export interface Parameter {
  readonly name: string;
  readonly group: ParameterGroup;
  readonly current: Quantity;
  readonly domain: string;
}

/** The form with an export to step: the label a what-if of it will carry, and the closed list. */
export interface OfferedForm {
  readonly kind: "offered";
  readonly label: string;
  readonly restsOn: string;
  /** Which plant is stepped, in the server's words: the evaluation's frozen plant, by version. */
  readonly plant: string;
  /** That only the nominal lane is stepped, in the server's words. */
  readonly lane: string;
  /** What each number is given to, in the server's words: what the model bears. */
  readonly figures: string;
  readonly lawCommit: string;
  readonly parameters: readonly Parameter[];
  /** The most parameters one what-if may change. */
  readonly mostChanges: number;
}

export type WhatIfForm =
  /** No export lies beside the run: the server's sentence, and no form. */
  | { readonly kind: "none"; readonly why: string }
  /** An export lies there and is refused: the server's sentence, and no form. */
  | { readonly kind: "refused"; readonly error: string }
  | OfferedForm;

function parameter(raw: unknown): Parameter {
  const row = object(raw, "a parameter");
  const name = text(row.name, "a parameter's name");
  if (!NAME.test(name)) throw new ShapeError("a parameter's name");
  return {
    name,
    group: oneOf(row.group, PARAMETER_GROUPS, "a parameter of the law or of the plant"),
    current: quantity({ value: row.value, unit: row.unit }, "a parameter's value with its unit"),
    domain: sentence(row.domain, "a parameter's domain in words"),
  };
}

/** The form route's answer: no export, an export refused, or the closed list to change. */
export function whatIfForm(value: unknown): WhatIfForm {
  const answer = object(value, "a what-if form");
  if (!flag(answer.export, "whether the run has an export"))
    return { kind: "none", why: sentence(answer.why, "why the run has no what-if") };
  if (answer.refused !== undefined && answer.refused !== null) {
    const refused = object(answer.refused, "why the export is refused");
    return { kind: "refused", error: sentence(refused.error, "why the export is refused") };
  }
  const parameters = list(answer.parameters, "a list of parameters").map(parameter);
  if (parameters.length === 0) throw new ShapeError("a form with a parameter to change");
  if (new Set(parameters.map((p) => p.name)).size !== parameters.length)
    throw new ShapeError("a list of parameters, each named once");
  const most = quantity(answer.most_changes, "the most changes of one what-if");
  const mostChanges = count(most.value, "the most changes of one what-if");
  if (mostChanges < 1) throw new ShapeError("the most changes of one what-if");
  return {
    kind: "offered",
    label: label(answer.label),
    restsOn: sentence(answer.rests_on, "what the base rests on"),
    plant: sentence(answer.plant, "which plant is stepped"),
    lane: sentence(answer.lane, "which lane is stepped"),
    figures: sentence(answer.figures, "what the numbers are given to"),
    lawCommit: lawCommit(answer.source),
    parameters,
    mostChanges,
  };
}

// -- one what-if ---------------------------------------------------------------------------------------

/** A parameter one what-if changed: its value as exported, and the value it was computed with. */
export interface Changed {
  readonly name: string;
  readonly old: Quantity;
  readonly new: Quantity;
}

/**
 * What the model read off one of its two computations. A number a fall left without a meaning
 * is ``null``; ``fellAt`` is ``null`` when the tilt never passed the fall angle.
 */
export interface Numbers {
  readonly steadySpeed: Quantity | null;
  readonly peakTiltAfterPush: Quantity | null;
  readonly fellAt: Quantity | null;
  readonly updatesBeyondTheLimit: Quantity;
}

/** One what-if: the base and the changed computation over the same x, trace for trace. */
export interface WhatIfRun {
  readonly label: string;
  readonly lawCommit: string;
  readonly changed: readonly Changed[];
  /** What the base rests on, in the server's words: it is computed, not recorded. */
  readonly restsOn: string;
  readonly x: Column;
  /** The base's traces: the what-if's by name, unit and order. */
  readonly base: readonly Column[];
  readonly traces: readonly Column[];
  readonly baseNumbers: Numbers;
  readonly numbers: Numbers;
}

function optionalQuantity(raw: unknown, what: string): Quantity | null {
  return raw === null || raw === undefined ? null : quantity(raw, what);
}

function numbers(raw: unknown): Numbers {
  const given = object(raw, "a what-if's numbers");
  return {
    steadySpeed: optionalQuantity(given.steady_speed, "a steady speed with its unit"),
    peakTiltAfterPush: optionalQuantity(given.peak_tilt_after_push, "a peak tilt with its unit"),
    fellAt: optionalQuantity(given.fell_at, "the time of a fall with its unit"),
    updatesBeyondTheLimit: quantity(
      given.updates_beyond_the_limit,
      "a count of updates beyond the limit",
    ),
  };
}

function changed(raw: unknown): Changed {
  const row = object(raw, "a changed parameter");
  return {
    name: text(row.name, "a changed parameter's name"),
    old: quantity(row.old, "a changed parameter's value as exported"),
    new: quantity(row.new, "a changed parameter's new value"),
  };
}

function traces(raw: unknown, x: Column, what: string): readonly Column[] {
  const found = list(raw, what).map((t) => column(t, "a trace"));
  if (found.length === 0) throw new ShapeError(`${what}, at least one`);
  for (const trace of found)
    if (trace.values.length !== x.values.length)
      throw new ShapeError(`${what}, each with one value per x`);
  return found;
}

/**
 * One what-if record: its fixed label and format, what was changed, and the base and the changed
 * computation as columns over one x. The base's traces are held to the what-if's.
 */
export function whatIfRun(value: unknown): WhatIfRun {
  const record = object(value, "a what-if");
  if (record.format !== WHAT_IF_FORMAT)
    throw new ShapeError("a what-if of a whole design in the format this page draws");
  if (record.axis !== "time") throw new ShapeError("a what-if over time");
  const x = column(record.x, "a what-if's x column");
  const base = object(record.base, "a what-if's base");
  const own = traces(record.traces, x, "a what-if's traces");
  const baseTraces = traces(base.traces, x, "the base's traces");
  // Each list as its names and units in order: equal lists of those are the same traces.
  const shape = (list: readonly { readonly name: string; readonly unit: string }[]) =>
    JSON.stringify(list.map((trace) => [trace.name, trace.unit]));
  if (shape(baseTraces) !== shape(own))
    throw new ShapeError("a base whose traces are the what-if's, by name, unit and order");
  const changes = list(record.changed, "a list of changed parameters").map(changed);
  if (changes.length === 0) throw new ShapeError("a what-if that changed a parameter");
  return {
    label: label(record.label),
    lawCommit: lawCommit(record.source),
    changed: changes,
    restsOn: sentence(base.rests_on, "what the base rests on"),
    x,
    base: baseTraces,
    traces: own,
    baseNumbers: numbers(base.numbers),
    numbers: numbers(record.numbers),
  };
}
