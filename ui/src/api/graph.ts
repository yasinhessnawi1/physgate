/**
 * The design graph's records as the server sends them: the graph at a revision, one node's
 * history, and the store's change list between two revisions. Each guard checks the fields the
 * graph views show; a quantity is refused unless it is a value with its unit.
 */
import type { Quantity } from "../design/quantity";
import { requireQuantity } from "../design/quantity";
import { count, flag, list, object, oneOf, optionalText, text } from "./check";
import { type GateCheck, gateCheck } from "./run";

export const DOMAINS = ["mechanical", "electrical", "control", "firmware", "cross"] as const;
export type Domain = (typeof DOMAINS)[number];

export interface NodeRecord {
  readonly id: string;
  readonly kind: string;
  readonly domain: Domain;
  readonly owner: string;
  /** The journal revision this state of the node was written at. */
  readonly revision: number;
  readonly constrains: readonly string[];
  readonly quantities: readonly (readonly [string, Quantity])[];
  /** Each quantity's recorded source and writer, by name; ``null`` where the record has none. */
  readonly provenance: Readonly<Record<string, Provenance>>;
}

/** The simulation record a quantity was read off, and how, as the node names it. */
export interface SeriesRef {
  readonly record: string;
  readonly extract: string;
  /** The trace a time extractor reads; ``null`` for a frequency extractor. */
  readonly trace: string | null;
}

/** Where a quantity's value came from, and who wrote it, as the node records them. */
export interface Provenance {
  readonly source: string | null;
  readonly writtenBy: string | null;
  /** The record it was read off, or ``null`` when it names none or names one malformed. */
  readonly series: SeriesRef | null;
  /**
   * The person who stated the value and the queue item it was stated on, where one did: the role
   * the record then names as its writer only owns the part. ``unread`` where the record holds such
   * a statement this page cannot read. Absent for a value a role or the plan set.
   */
  readonly declared?: { readonly operator: string; readonly itemId: string } | "unread";
}

/**
 * The record a quantity names, or ``null``. A reference that is not the shape a link needs is
 * no link: it never refuses the node, whose value and unit are what the graph shows.
 */
function seriesOf(value: unknown): SeriesRef | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  const { record, extract, trace } = value as Record<string, unknown>;
  if (typeof record !== "string" || record === "" || typeof extract !== "string") return null;
  if (trace !== undefined && trace !== null && typeof trace !== "string") return null;
  return { record, extract, trace: typeof trace === "string" ? trace : null };
}

/** Who stated a value, or ``unread``: a malformed one never refuses the node, nor names a role. */
function declaredOf(value: unknown): NonNullable<Provenance["declared"]> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return "unread";
  const { operator, item_id: itemId } = value as Record<string, unknown>;
  if (typeof operator !== "string" || operator === "") return "unread";
  if (typeof itemId !== "string" || itemId === "") return "unread";
  return { operator, itemId };
}

function provenanceOf(quantities: Record<string, unknown>): Readonly<Record<string, Provenance>> {
  return Object.fromEntries(
    Object.entries(quantities).map(([name, raw]) => {
      const q = object(raw, "a quantity");
      return [
        name,
        {
          source: optionalText(q.source, "a quantity's source"),
          writtenBy: optionalText(q.written_by, "a quantity's writer"),
          series: seriesOf(q.series),
          ...(q.declared === undefined || q.declared === null
            ? {}
            : { declared: declaredOf(q.declared) }),
        },
      ];
    }),
  );
}

/** A node as the server sends it beside its revision: ``{revision, node}``. */
export function nodeAt(value: unknown): NodeRecord {
  const entry = object(value, "a node at a revision");
  const node = object(entry.node, "a node");
  const quantities = object(node.quantities, "a node's quantities");
  return {
    id: text(node.id, "a node id"),
    kind: text(node.kind, "a node kind"),
    domain: oneOf(node.domain, DOMAINS, "a node domain"),
    owner: text(node.owner_role, "a node's owner"),
    revision: count(entry.revision, "a revision"),
    constrains: list(node.constrains, "a node's edges").map((t) => text(t, "an edge target")),
    quantities: Object.entries(quantities).map(([name, q]): readonly [string, Quantity] => [
      name,
      requireQuantity(q),
    ]),
    provenance: provenanceOf(quantities),
  };
}

/**
 * The gate call that judged a node as this graph holds it: the line's number, and whether a
 * record of the call names the node. A call that names it nowhere passed, and that is no pass of
 * the node.
 */
export interface NodeGate {
  readonly seq: number;
  readonly named: boolean;
}

export interface GraphAt {
  readonly revision: number;
  readonly headRevision: number;
  /** By node id. A node the run's log leaves in doubt is not in it. */
  readonly judged: ReadonlyMap<string, NodeGate>;
  /**
   * The checks of the gate's calls at the parts' release, which judged the values a person stated
   * before any design task ran. They are not among the run's gate checks, which are counted.
   */
  readonly releaseChecks: readonly GateCheck[];
  /** The parts whose stated values the last of those calls checked and left in doubt, by id. */
  readonly leftOpen: ReadonlySet<string>;
  readonly nodes: readonly NodeRecord[];
}

function judgedOf(value: unknown): ReadonlyMap<string, NodeGate> {
  if (value === undefined) return new Map();
  return new Map(
    Object.entries(object(value, "the gate calls by node")).map(([id, raw]) => {
      const gate = object(raw, "a node's gate call");
      return [
        id,
        {
          seq: count(gate.seq, "a sequence number"),
          named: flag(gate.named, "whether a record names the node"),
        },
      ];
    }),
  );
}

/** The graph at a revision; the head graph's answer names no revision and is the head's. */
export function graphAt(value: unknown): GraphAt {
  const graph = object(value, "a graph");
  const head = count(graph.head_revision, "a head revision");
  return {
    revision: graph.revision === undefined ? head : count(graph.revision, "a revision"),
    headRevision: head,
    judged: judgedOf(graph.judged),
    releaseChecks:
      graph.release_checks === undefined
        ? []
        : list(graph.release_checks, "the checks at the parts' release").map(gateCheck),
    leftOpen: new Set(
      graph.left_open === undefined
        ? []
        : list(graph.left_open, "the parts left open").map((id) => text(id, "a node id")),
    ),
    nodes: Object.values(object(graph.nodes, "the graph's nodes")).map(nodeAt),
  };
}

/** Who stated a part's values before any try: a person, or a rule of the run where none decides. */
export type Stater = "person" | "rule";

/** Who wrote a revision. ``null``: not recorded. */
export type Writer =
  "decomposition" | Stater | { readonly subtask: string; readonly attempt: number } | null;

export interface HistoryEntry {
  readonly revision: number;
  readonly op: "create" | "write" | "rollback";
  readonly version: number;
  readonly writtenBy: Writer;
  readonly node: NodeRecord;
}

export interface NodeHistory {
  readonly nodeId: string;
  readonly baseline: number;
  readonly history: readonly HistoryEntry[];
}

function writer(value: unknown): Writer {
  if (value === null) return null;
  if (value === "decomposition" || value === "person" || value === "rule") return value;
  const by = object(value, "a writer");
  return { subtask: text(by.subtask_id, "a subtask id"), attempt: count(by.attempt, "an attempt") };
}

export function nodeHistory(value: unknown): NodeHistory {
  const answer = object(value, "a node's history");
  return {
    nodeId: text(answer.node_id, "a node id"),
    baseline: count(answer.baseline, "a baseline revision"),
    history: list(answer.history, "a history").map((raw) => {
      const entry = object(raw, "a history entry");
      return {
        revision: count(entry.revision, "a revision"),
        op: oneOf(entry.op, ["create", "write", "rollback"] as const, "a journal op"),
        version: count(entry.version, "a version"),
        writtenBy: writer(entry.written_by),
        node: nodeAt({ revision: entry.revision, node: entry.node }),
      };
    }),
  };
}

export interface Change {
  readonly revision: number;
  readonly nodeId: string;
  readonly version: number;
  readonly op: "create" | "write" | "rollback";
}

export interface GraphDiff {
  readonly from: number;
  readonly to: number;
  readonly changes: readonly Change[];
  readonly nodes: readonly {
    readonly id: string;
    readonly before: NodeRecord | null;
    readonly after: NodeRecord | null;
  }[];
}

export function graphDiff(value: unknown): GraphDiff {
  const answer = object(value, "a diff");
  return {
    from: count(answer.from, "a revision"),
    to: count(answer.to, "a revision"),
    changes: list(answer.changes, "a change list").map((raw) => {
      const change = object(raw, "a change");
      return {
        revision: count(change.revision, "a revision"),
        nodeId: text(change.node_id, "a node id"),
        version: count(change.version, "a version"),
        op: oneOf(change.op, ["create", "write", "rollback"] as const, "a journal op"),
      };
    }),
    nodes: Object.entries(object(answer.nodes, "the changed nodes")).map(([id, raw]) => {
      const sides = object(raw, "a changed node");
      return {
        id,
        before: sides.before === null ? null : nodeAt(sides.before),
        after: sides.after === null ? null : nodeAt(sides.after),
      };
    }),
  };
}
