/**
 * The records the smoke page reads, as the server sends them, with a guard for each that
 * checks the fields the page shows. A field the page does not show is not checked here and
 * not shown.
 */
import type { GateMode } from "../design/components/verdict/GateMode";
import type { OsLayer } from "../design/components/system/OsLayerBadge";
import type { Verdict } from "../design/components/verdict/verdict";
import { DOMAINS, type Domain } from "./graph";
import type { Quantity } from "../design/quantity";
import { requireQuantity } from "../design/quantity";
import { ShapeError } from "./client";

function object(value: unknown, what: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new ShapeError(what);
  return value as Record<string, unknown>;
}

function text(value: unknown, what: string): string {
  if (typeof value !== "string") throw new ShapeError(what);
  return value;
}

function optionalText(value: unknown, what: string): string | null {
  return value === null || value === undefined ? null : text(value, what);
}

function optionalFlag(value: unknown, what: string): boolean | null {
  if (value === null || value === undefined) return null;
  if (typeof value !== "boolean") throw new ShapeError(what);
  return value;
}

function count(value: unknown, what: string): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 0)
    throw new ShapeError(what);
  return value;
}

function gateMode(value: unknown): GateMode {
  if (value === "on" || value === "observe" || value === "off") return value;
  throw new ShapeError("a gate mode");
}

function osLayer(value: unknown): OsLayer | null {
  if (value === null || value === undefined) return null;
  const layer = object(value, "an OS layer state");
  if (layer.state === "present") {
    const mechanism = layer.mechanism;
    if (mechanism !== "seatbelt" && mechanism !== "bubblewrap") {
      throw new ShapeError("an OS layer mechanism");
    }
    return { state: "present", mechanism };
  }
  if (layer.state === "absent") {
    return {
      state: "absent",
      reason: text(layer.reason, "an OS layer reason"),
      noOsProtection: layer.no_os_protection === true,
    };
  }
  throw new ShapeError("an OS layer state");
}

export interface RunListing {
  readonly root: number;
  readonly name: string;
  readonly runId: string | null;
  readonly manifestId: string | null;
  readonly gateMode: GateMode | null;
  /** ``null`` for a run recorded before the OS layer was measured, or an unreadable one. */
  readonly osLayer: OsLayer | null;
  readonly error: string | null;
  /** When the run's log began, as recorded; ``null`` when it has none or it was not read. */
  readonly started?: string | null;
}

export function runListing(value: unknown): readonly RunListing[] {
  const runs = object(value, "a run list").runs;
  if (!Array.isArray(runs)) throw new ShapeError("a run list");
  return runs.map((raw) => {
    const run = object(raw, "a run");
    const failed = run.error !== undefined;
    return {
      root: count(run.root, "a root position"),
      name: text(run.name, "a run name"),
      runId: failed ? null : text(run.run_id, "a run id"),
      manifestId: failed ? null : text(run.manifest_id, "a manifest id"),
      gateMode: failed ? null : gateMode(run.gate_mode),
      osLayer: failed ? null : osLayer(run.os_layer),
      error: failed ? text(run.error, "a refusal") : null,
      started:
        failed || run.started === undefined || run.started === null
          ? null
          : text(run.started, "a start time"),
    };
  });
}

export interface RunConfig {
  readonly manifestId: string;
  readonly runId: string;
  readonly gateMode: GateMode;
  readonly harnessCommit: string | null;
  readonly auth: string;
  /** The brief's digest and the seed: two runs of one brief and seed may still differ in more than the mode. */
  readonly briefSha256: string;
  readonly seed: number;
  /** The model each role's sessions ran on, by role, as the run recorded it. */
  readonly roleModels: Readonly<Record<string, string>>;
  /** The model the brief was split by, as recorded; ``null`` when the run names none. */
  readonly decompositionModel: string | null;
  /** The model each role's reviewer ran on, by role, as recorded. */
  readonly reviewerModels: Readonly<Record<string, string>>;
  /** Whether the run's role sessions ran inside the OS layer; ``null`` if not recorded. */
  readonly osLayer: OsLayer | null;
  /**
   * The attempts a subtask gets before it goes to a person: the harness's own constant, sent
   * beside the record by the server, not part of it. ``null`` when the server sent none.
   */
  readonly repairBudget: number | null;
  /**
   * Who reviews the modules (``off`` for no one), whether the plan is reviewed, and whether the
   * roles' skill files and hooks are on. ``null`` in a run that recorded no such setting.
   */
  readonly reviewers?: string | null;
  readonly designReview?: string | null;
  readonly skills?: string | null;
  readonly hooks?: string | null;
  /** Whether the run leaves a part out on purpose, to measure it; ``null`` if not recorded. */
  readonly ablation?: boolean | null;
  /**
   * The configuration as recorded, only to hold two runs' settings against each other. What was
   * withheld from the sessions is left out here, so the page never carries it.
   */
  readonly recorded?: Readonly<Record<string, unknown>>;
}

/** The keys that name what the sessions must not see. */
const WITHHELD = /^(held_out|withheld)/;

export function runConfig(value: unknown): RunConfig {
  const answer = object(value, "a run configuration");
  const config = object(answer.config, "a run configuration");
  const harness = object(config.harness, "the harness record");
  const models = object(config.models, "the run's models");
  return {
    manifestId: text(answer.manifest_id, "a manifest id"),
    runId: text(config.run_id, "a run id"),
    gateMode: gateMode(config.gate_mode),
    harnessCommit: optionalText(harness.commit, "a commit"),
    auth: text(config.auth, "an auth mode"),
    briefSha256: text(config.brief_sha256, "a brief digest"),
    seed: count(config.seed, "a seed"),
    roleModels: Object.fromEntries(
      Object.entries(object(models.roles, "the role models")).map(([role, m]) => [
        role,
        text(m, "a model string"),
      ]),
    ),
    decompositionModel: optionalText(models.decomposition, "a model string"),
    reviewerModels:
      models.reviewers === undefined || models.reviewers === null
        ? {}
        : Object.fromEntries(
            Object.entries(object(models.reviewers, "the reviewer models")).map(([role, m]) => [
              role,
              text(m, "a model string"),
            ]),
          ),
    osLayer: osLayer(config.os_layer),
    repairBudget:
      answer.repair_budget === undefined || answer.repair_budget === null
        ? null
        : count(answer.repair_budget, "the attempts a subtask gets"),
    reviewers: optionalText(config.reviewers, "who reviews"),
    designReview: optionalText(config.design_review, "whether the plan is reviewed"),
    skills: optionalText(config.skills, "whether the skill files are on"),
    hooks: optionalText(config.hooks, "whether the hooks are on"),
    ablation: optionalFlag(config.ablation, "whether the run is an ablation"),
    recorded: Object.fromEntries(Object.entries(config).filter(([key]) => !WITHHELD.test(key))),
  };
}

function outcome(value: unknown): Verdict {
  if (value === "pass" || value === "fail" || value === "warn" || value === "unchecked")
    return value;
  throw new ShapeError("a check outcome");
}

function ledgerResult(value: unknown): Verdict | "skipped" | null {
  if (value === null) return null;
  if (value === "pass" || value === "fail" || value === "skipped") return value;
  throw new ShapeError("a ledger result");
}

/**
 * A review's result on a ledger line: a gate's, or ``blocked``, which only a review records: its
 * issued specification lacks what a check needs. Never a verdict, so never drawn as one.
 */
function reviewResult(value: unknown): Verdict | "skipped" | "blocked" | null {
  return value === "blocked" ? value : ledgerResult(value);
}

export interface LedgerLine {
  readonly id: string;
  readonly role: string;
  readonly attempts: number;
  readonly gate: Verdict | "skipped" | null;
  readonly review: Verdict | "skipped" | "blocked" | null;
  readonly mergeCommit: string | null;
  /**
   * What put a merged task back to work: ``follow_up`` where the harness ordered it after sizing's
   * change, or the queue item whose decision did. The harness copies it to each later line of the
   * task. ``null`` where the line names none; absent in a line made by hand.
   */
  readonly reopenedBy?: string | null;
  /**
   * The results of a follow-up that ended without a merge: the line's own gate and review are then
   * the earlier merge's, which stands. ``null`` where the line holds none.
   */
  readonly followUpGate?: Verdict | "skipped" | null;
  readonly followUpReview?: Verdict | "skipped" | "blocked" | null;
}

export function ledgerLine(value: unknown): LedgerLine {
  const line = object(value, "a ledger line");
  return {
    id: text(line.id, "a subtask id"),
    role: text(line.assigned_role, "a role"),
    attempts: count(line.attempt_count, "an attempt count"),
    gate: ledgerResult(line.gate_result),
    review: reviewResult(line.review_result),
    mergeCommit: optionalText(line.merge_commit, "a commit"),
    reopenedBy: optionalText(line.reopened_by, "what reopened a task"),
    // Left out of a line that holds none, so an older line reads as not recorded.
    followUpGate: ledgerResult(line.follow_up_gate_result ?? null),
    followUpReview: reviewResult(line.follow_up_review_result ?? null),
  };
}

export interface GateEventLine {
  readonly seq: number;
  readonly subtask: string;
  readonly check: string;
  readonly scope: string;
  readonly mode: GateMode;
  readonly outcome: Verdict;
  readonly value: Quantity | null;
  readonly node: string | null;
  readonly reviewerHadPassed: boolean | null;
  /** How many values the check looked at; ``null`` where the line does not say. */
  readonly evaluated: number | null;
}

export function gateEventLine(value: unknown): GateEventLine {
  const line = object(value, "a gate event");
  const passed = line.reviewer_had_passed;
  if (passed !== null && typeof passed !== "boolean") throw new ShapeError("a reviewer verdict");
  return {
    seq: count(line.seq, "a sequence number"),
    subtask: text(line.subtask_id, "a subtask id"),
    check: text(line.name, "a check name"),
    scope: text(line.scope, "a scope"),
    mode: gateMode(line.gate_mode),
    outcome: outcome(line.outcome),
    value: line.value === null ? null : requireQuantity(line.value),
    node: optionalText(line.node, "a node id"),
    reviewerHadPassed: passed,
    evaluated:
      line.evaluated === null || line.evaluated === undefined
        ? null
        : count(line.evaluated, "an evaluated count"),
  };
}

export interface GraphRecord {
  readonly headRevision: number;
  readonly nodes: readonly {
    readonly id: string;
    readonly kind: string;
    readonly domain: Domain;
    readonly revision: number;
    readonly constrains: readonly string[];
    readonly quantities: readonly (readonly [string, Quantity])[];
  }[];
}

/** A node's domain: one of the schema's five, or the record is refused. */
function domainOf(value: unknown): Domain {
  const found = DOMAINS.find((d) => d === value);
  if (found === undefined) throw new ShapeError("a node domain");
  return found;
}

export function graphRecord(value: unknown): GraphRecord {
  const graph = object(value, "a graph");
  const nodes = object(graph.nodes, "the graph's nodes");
  return {
    headRevision: count(graph.head_revision, "a revision"),
    nodes: Object.entries(nodes).map(([id, raw]) => {
      const entry = object(raw, "a graph entry");
      const node = object(entry.node, "a node");
      const constrains = node.constrains;
      if (!Array.isArray(constrains)) throw new ShapeError("a node's edges");
      return {
        id,
        kind: text(node.kind, "a node kind"),
        domain: domainOf(node.domain),
        revision: count(entry.revision, "a revision"),
        constrains: constrains.map((c) => text(c, "an edge target")),
        quantities: Object.entries(object(node.quantities, "a node's quantities")).map(
          ([name, q]): readonly [string, Quantity] => [name, requireQuantity(q)],
        ),
      };
    }),
  };
}

export interface CostRow {
  readonly model: string;
  readonly outputTokens: Quantity;
  readonly usd: Quantity;
}

export interface CostRecord {
  readonly usd: Quantity;
  readonly nok: Quantity;
  readonly basis: string;
  readonly pricesDate: string;
  readonly partial: boolean;
  /** Per model: its output tokens and what all its tokens cost, as the cost line recorded. */
  readonly rows: readonly CostRow[];
  /**
   * The figure is a lower bound: some call's cache writes were priced at the five-minute rate,
   * or its result was not reached (a review, whose root the server is never told).
   */
  readonly lowerBound: boolean;
  /** The calls the figure is short by, by attribution: unread, or their writes' cache unread. */
  readonly unpriced: readonly string[];
  /**
   * The calls that hold a response cut off by a connection error, by attribution: its tokens are
   * in none of the binary's totals and in no figure here, and whether it was billed is unknown.
   */
  readonly cutShort: readonly string[];
  /**
   * The calls with a response cut off that the figures count with what it started with: what it
   * had written when it was cut is in none, so the cost is a lower bound for these too.
   */
  readonly cutCounted?: readonly string[];
}

function names(value: unknown, what: string): readonly string[] {
  if (!Array.isArray(value)) throw new ShapeError(what);
  return value.map((name) => text(name, what));
}

/** The calls a line's reconciliation names unread, or with their writes' cache unread, once each. */
function unpriced(value: unknown): readonly string[] {
  if (value === null || value === undefined) return [];
  const held = object(value, "a cost line's reconciliation");
  const unread = names(held.unread, "the calls with no result read");
  const ttl = names(held.ttl_unread, "the calls with no cache lifetime read");
  return [...unread, ...ttl.filter((call) => !unread.includes(call))];
}

/** The calls a line names with a cut-off response; a line with none leaves the key out. */
function cutShort(value: unknown): readonly string[] {
  if (value === undefined) return [];
  return Object.keys(object(value, "the cut-off responses' tokens"));
}

function costRows(value: unknown): readonly unknown[] {
  if (!Array.isArray(value)) throw new ShapeError("the cost line's rows");
  return value;
}

export function costRecord(value: unknown): CostRecord {
  const line = object(value, "a cost line");
  const partial = line.partial;
  if (typeof partial !== "boolean") throw new ShapeError("a partial flag");
  const lowerBound = line.lower_bound;
  if (typeof lowerBound !== "boolean") throw new ShapeError("a lower-bound flag");
  return {
    usd: requireQuantity({ value: text(line.usd, "an exact amount"), unit: "USD" }),
    nok: requireQuantity({ value: text(line.nok, "an exact amount"), unit: "NOK" }),
    basis: text(line.basis, "a cost basis"),
    pricesDate: text(line.prices_date, "a price sheet date"),
    partial,
    rows: costRows(line.rows).map((raw) => {
      const row = object(raw, "a cost row");
      const tokens = object(row.tokens, "a row's tokens");
      return {
        model: text(row.model, "a model string"),
        outputTokens: requireQuantity({
          value: count(tokens.output_tokens, "output tokens"),
          unit: "tok",
        }),
        usd: requireQuantity({ value: text(row.usd, "an exact amount"), unit: "USD" }),
      };
    }),
    lowerBound,
    unpriced: unpriced(line.reconciliation),
    cutShort: cutShort(line.not_in_binary_totals_billing_unknown),
    ...(line.cut_short_in_binary_totals === undefined
      ? {}
      : { cutCounted: cutShort(line.cut_short_in_binary_totals) }),
  };
}

export function priceDates(value: unknown): readonly string[] {
  const prices = object(value, "a list of price sheets").prices;
  if (!Array.isArray(prices)) throw new ShapeError("a list of price sheets");
  return prices.map((date) => text(date, "a price sheet date"));
}

export interface SealedSession {
  readonly sessionId: string;
  readonly subtask: string;
  readonly attempt: number;
  readonly length: Quantity;
}

/** The sessions whose trajectory the run sealed, from its event log. */
export function sealedSessions(events: readonly unknown[]): readonly SealedSession[] {
  const found: SealedSession[] = [];
  for (const raw of events) {
    const event = object(raw, "an event");
    if (
      event.kind !== "session_ended" ||
      event.trajectory_seal === null ||
      event.trajectory_seal === undefined
    )
      continue;
    const seal = object(event.trajectory_seal, "a seal");
    found.push({
      sessionId: text(event.session_id, "a session id"),
      subtask: text(event.subtask_id, "a subtask id"),
      attempt: count(event.attempt, "an attempt"),
      length: requireQuantity({ value: count(seal.length, "a length"), unit: "B" }),
    });
  }
  return found;
}

/** An event line, kept whole: the page only reads it to find sealed sessions and to count. */
export function anyEvent(value: unknown): unknown {
  return object(value, "an event");
}
