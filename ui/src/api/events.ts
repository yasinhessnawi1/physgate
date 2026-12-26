/**
 * A run's event log, read for the lines the screens turn into sentences. Each line keeps its
 * sequence number, its time and its kind; the fields a sentence is built from are checked here,
 * and a line of a kind no screen reads is kept as its kind alone. Nothing is counted here.
 */
import type { GateMode } from "../design/components/verdict/GateMode";
import { type Quantity, requireQuantity } from "../design/quantity";
import { count, flag, list, object, oneOf, optionalCount, optionalText, text } from "./check";
import { ShapeError } from "./client";

/** The precedence table's levels, by the names a ruling's line holds. */
export const LEVELS = ["gate", "person", "sizing", "queue"] as const;
export type Level = (typeof LEVELS)[number];
/** What ended a subtask rejected: a person, the fix a person ordered, or sizing's closing pass. */
const REJECTED_BY = ["person", "fix_not_accepted", "closing_pass"] as const;
/** How a held dispatch was let go, or why one was never held, as the loop writes it. */
export const RELEASED_HOW = [
  "merged",
  "ended_unmerged",
  "waits_for_closing_pass",
  "mutual_readers",
  "producer_waits_for_reader",
  "producer_held_for_good",
] as const;

/** Why a builder is held until the design it implements merges, as the loop writes it. */
export const BUILDER_HELD_WHY = [
  "escalated",
  "ended_unmerged",
  "designer_held",
  "not_merged",
] as const;

/**
 * The name every decision a fixed rule wrote is signed with, in a run where the rules decide and
 * no person does. A Python test holds it to the harness's own.
 */
export const RULES_SIGN_AS = "no person signed (level 5)";

/** What raises a decided part again at the release, as the loop writes it. */
export const RAISED_BY = ["gate", "interface"] as const;
export type RaisedBy = (typeof RAISED_BY)[number];

interface Line {
  readonly seq: number;
  readonly ts: string;
}

export type RunEvent = Line &
  (
    | {
        readonly kind: "run_started";
        readonly runId: string;
        readonly mode: GateMode;
        /** Whether fixed rules decide in this run where a person would; absent where none do. */
        readonly rulesDecide?: boolean;
      }
    | {
        readonly kind: "decomposed";
        readonly model: string;
        readonly subtasks: number;
        readonly interfaceNodes: readonly string[];
        /** The parts a person decides, in a run that asks which they have; ``null`` otherwise. */
        readonly components?: readonly PlanComponent[] | null;
      }
    | {
        readonly kind: "parts_released";
        /** Each component's item and the choice that released it, in the plan's order. */
        readonly choices: readonly { readonly itemId: string; readonly choice: string }[];
      }
    | {
        readonly kind: "parts_raised_again";
        /** What raised them: the release's gate call, or an interface that holds another value. */
        readonly cause: RaisedBy;
        /** Each part's new item, in the line's order. */
        readonly itemIds: readonly string[];
      }
    | { readonly kind: "subtask_planned"; readonly subtask: string; readonly role: string }
    | {
        readonly kind: "session_ended";
        readonly subtask: string;
        readonly attempt: number;
        readonly sessionId: string;
        readonly outcome: string;
        readonly cause: string | null;
        readonly sealed: boolean;
      }
    | {
        readonly kind: "gate_ran";
        readonly subtask: string;
        readonly attempt: number;
        readonly verdict: string;
        readonly mode: string;
        readonly finding: string;
        readonly failingCheck: string | null;
        readonly value: Quantity | null;
      }
    | { readonly kind: "gate_skipped"; readonly subtask: string; readonly attempt: number }
    | {
        readonly kind: "review_ran";
        readonly subtask: string;
        readonly attempt: number;
        readonly verdict: string;
        readonly finding: string | null;
        readonly reviewerModel: string | null;
        readonly sessionId: string | null;
        /** How many times the review's session compacted before its verdict; null when none. */
        readonly compactions: number | null;
      }
    /** A review that reached no verdict on the attempt: never a pass or a fail. */
    | {
        readonly kind: "review_unavailable";
        readonly subtask: string;
        readonly attempt: number;
        readonly cause: string;
        readonly detail: string | null;
        readonly reviewerModel: string | null;
        /** How many times the review's session compacted before it ended; null when none. */
        readonly compactions: number | null;
      }
    | {
        readonly kind: "attempt_rejected";
        readonly subtask: string;
        readonly attempt: number;
        readonly findingSource: string;
        readonly finding: string;
      }
    | { readonly kind: "escalated"; readonly subtask: string; readonly itemId: string }
    | {
        readonly kind: "merged";
        readonly subtask: string;
        readonly attempt: number;
        readonly mergeCommit: string | null;
      }
    | { readonly kind: "integration_gate_ran"; readonly verdict: string; readonly mode: string }
    | { readonly kind: "integration_gate_skipped"; readonly reason: string }
    | {
        readonly kind: "stage_entered";
        readonly subtask: string;
        readonly attempt: number;
        readonly stage: string;
      }
    /** Integration's declaration, read from its checked commit: the modules it names complete. */
    | {
        readonly kind: "completion_declared";
        readonly subtask: string;
        readonly attempt: number;
        readonly modules: readonly string[];
      }
    | {
        readonly kind: "module_completed";
        readonly subtask: string;
        readonly declaredBy: string;
        readonly attempt: number;
      }
    | { readonly kind: "contract_pairs_planned"; readonly pairs: readonly ContractPair[] }
    | {
        readonly kind: "contract_tested";
        readonly pair: ContractPair;
        readonly outcome: string;
        readonly first: boolean;
      }
    | {
        readonly kind: "integration_state_issued";
        readonly subtask: string;
        readonly attempt: number;
        readonly length: number;
      }
    /** A domain's dispute of sizing's value: what it proposes, and its reason in its own words. */
    | {
        readonly kind: "dispute_recorded";
        readonly subtask: string;
        readonly attempt: number;
        readonly node: string;
        readonly quantity: string;
        readonly proposed: Quantity;
        readonly reason: string;
      }
    /** A dispute ruled: the level that stands, and the revision sizing's value was read at. */
    | {
        readonly kind: "arbitration_decided";
        readonly subtask: string;
        readonly attempt: number;
        readonly node: string;
        readonly quantity: string;
        readonly level: Level;
        readonly heldRevision: number;
      }
    /** A failed clause of a contract ruled: by name and level, and how many nodes fail it. */
    | {
        readonly kind: "contract_ruled";
        readonly interface: string;
        readonly quantity: string | null;
        readonly level: Level;
        readonly failing: number;
      }
    | { readonly kind: "contract_item_raised"; readonly itemId: string }
    | {
        readonly kind: "attempt_returned";
        readonly subtask: string;
        readonly attempt: number;
        readonly itemId: string;
      }
    | {
        readonly kind: "subtask_reopened";
        readonly subtask: string;
        readonly attempt: number;
        /** The decision's item; null on a follow-up, which code ordered and which owes edges. */
        readonly itemId: string | null;
        readonly owed: number;
        readonly mergeCommit: string;
      }
    | {
        readonly kind: "follow_up_ended";
        readonly subtask: string;
        readonly attempt: number;
        readonly why: string;
      }
    /** The sign-off items a clean merge raised: each item and the module it is about. */
    | {
        readonly kind: "sign_offs_raised";
        readonly subtask: string;
        readonly attempt: number;
        readonly raised: readonly { readonly itemId: string; readonly module: string }[];
      }
    /** A module's sign-off raised again on values the graph moved with no item raised on them. */
    | {
        readonly kind: "sign_off_raised_again";
        readonly subtask: string;
        readonly attempt: number;
        readonly found: "merge" | "completion";
        readonly itemId: string;
        readonly module: string;
      }
    /** No follow-up is owed before the integration call, while a sign-off waits. */
    | { readonly kind: "no_follow_up_owed" }
    /** The one fix a rejected sign-off ordered ended without a merge. */
    | {
        readonly kind: "sign_off_fix_ended";
        readonly subtask: string;
        readonly attempt: number;
        readonly why: string;
      }
    | {
        readonly kind: "subtask_rejected";
        readonly subtask: string;
        readonly attempt: number;
        readonly by: (typeof REJECTED_BY)[number];
        readonly itemId: string | null;
      }
    /** A subtask's dispatch held while a subtask it reads from is with a person. */
    | {
        readonly kind: "dispatch_held";
        readonly subtask: string;
        readonly producer: string;
        readonly itemId: string;
        readonly interfaces: readonly string[];
      }
    /** A held dispatch let go, or a dispatch not held because the two read from each other. */
    | {
        readonly kind: "dispatch_released";
        readonly subtask: string;
        readonly producer: string;
        readonly itemId: string;
        readonly outcome: (typeof RELEASED_HOW)[number];
      }
    /** The modules that build what another designs, read from the plan before any runs. */
    | {
        readonly kind: "design_pairs_planned";
        readonly pairs: readonly DesignPair[];
        readonly mutual: readonly DesignPair[];
        /** Builders the plan lists before the designer whose design they may build. */
        readonly misordered: readonly DesignPair[];
      }
    /** A builder's dispatch held: the module whose design it implements has not merged. */
    | {
        readonly kind: "builder_held";
        readonly subtask: string;
        readonly designer: string;
        readonly nodes: readonly string[];
        readonly why: (typeof BUILDER_HELD_WHY)[number];
        readonly itemId: string | null;
        readonly chain: readonly string[] | null;
      }
    /** A builder's hold let go: the module whose design it implements merged. */
    | {
        readonly kind: "builder_released";
        readonly subtask: string;
        readonly designer: string;
        readonly nodes: readonly string[];
      }
    /** A decision on a queue item, taken by the run: a person's, or the one a fixed rule wrote. */
    | {
        readonly kind: "decision_taken";
        readonly subtask: string | null;
        readonly itemId: string;
        readonly verb: string | null;
        readonly position: string | null;
        readonly note: string | null;
        readonly resolvedBy: string;
        /** Whether it acts in the run, or is only recorded. */
        readonly acts: boolean;
        /** Whether it is held: it does not act yet, and is taken again once the operator confirms it. */
        readonly held: boolean;
      }
    /** A fixed rule applied where a person would decide; written before what the rule does. */
    | {
        readonly kind: "rule_applied";
        readonly rule: string;
        readonly subtask: string | null;
        readonly itemId: string | null;
        readonly verb: string | null;
        readonly position: string | null;
        readonly detail: string;
      }
    /** A design task that ended with nothing accepted, started again as ``successor``. */
    | {
        readonly kind: "subtask_restarted";
        readonly subtask: string;
        readonly successor: string;
        readonly number: number;
        readonly by: string;
        /** The harness's own tasks replaced with it, because their work names the old one. */
        readonly alsoReplaced: readonly { readonly subtask: string; readonly successor: string }[];
      }
    | { readonly kind: "halted"; readonly reason: string; readonly detail: string }
    | { readonly kind: "resumed"; readonly subtask: string }
    | {
        readonly kind: "incident";
        readonly subtask: string | null;
        readonly cause: string;
        readonly detail: string;
      }
    /** The plan's review: the item the run is held on where it did not pass, else ``null``. */
    | { readonly kind: "design_review_ran"; readonly heldItem: string | null }
    | { readonly kind: "other"; readonly recorded: string }
  );

/** A module that builds what another designs: the two subtasks, and the design's nodes. */
export interface DesignPair {
  readonly designer: string;
  readonly builder: string;
  readonly nodes: readonly string[];
}

/** Two modules whose shared interfaces a contract holds, each by its name in the plan. */
export interface ContractPair {
  readonly producer: string;
  readonly consumer: string;
  readonly interfaces: readonly string[];
}

/** A review's compaction count: absent, or at least one, as the record writes it. */
function compactionCount(value: unknown): number | null {
  const found = optionalCount(value, "a compaction count");
  if (found === 0) throw new ShapeError("a compaction count");
  return found;
}

function contractPair(value: unknown): ContractPair {
  const p = object(value, "a contract pair");
  return {
    producer: text(object(p.producer, "a producer").module, "a module"),
    consumer: text(object(p.consumer, "a consumer").module, "a module"),
    interfaces: list(p.interfaces, "interfaces").map((i) => text(i, "an interface")),
  };
}

/**
 * One physical part of the design as the decomposition lists it (ARCH-122): its node, the domain
 * it is of, the role of the module it belongs to, a label a person knows it by, and the names of
 * the quantities a part on hand states, its own and those more than one domain reads.
 */
export interface PlanComponent {
  readonly node: string;
  readonly domain: string;
  readonly role: string;
  readonly label: string;
  readonly own: readonly string[];
  readonly shared: readonly string[];
  /** How many pieces the plan says the design needs; absent on a plan made before it said. */
  readonly quantity?: number;
  /** The maker's part number the plan names, unverified; absent where it names none. */
  readonly partNumber?: string;
}

function designPair(value: unknown): DesignPair {
  const p = object(value, "a design pair");
  return {
    designer: text(p.designer, "a designing subtask"),
    builder: text(p.builder, "a building subtask"),
    nodes: list(p.nodes, "a design's nodes").map((n) => text(n, "a node")),
  };
}

/** A count of pieces: a whole number of at least one, with the unit one. */
function pieces(value: unknown): number {
  const q = object(value, "a count of pieces");
  const n = count(q.value, "a count of pieces");
  if (n < 1 || q.unit !== "1") throw new ShapeError("a count of pieces");
  return n;
}

function planComponent(value: unknown): PlanComponent {
  const c = object(value, "a component of the plan");
  const names = (raw: unknown, what: string) => list(raw, what).map((n) => text(n, "a name"));
  return {
    node: text(c.node, "a component's node"),
    domain: text(c.domain, "a component's domain"),
    role: text(c.role, "a component's role"),
    label: text(c.label, "a component's label"),
    own: names(c.own, "a component's own names"),
    shared: names(c.shared, "a component's shared names"),
    ...(c.quantity === undefined || c.quantity === null ? {} : { quantity: pieces(c.quantity) }),
    ...(c.part_number === undefined || c.part_number === null
      ? {}
      : { partNumber: text(c.part_number, "a part number") }),
  };
}

/** One event line as the screens read it; a line of another shape is refused whole. */
/** A sign-off item a line raised: its id and the module it is about. */
function raisedSignature(value: unknown): { readonly itemId: string; readonly module: string } {
  const r = object(value, "a sign-off item raised");
  return { itemId: text(r.item_id, "an item id"), module: text(r.module, "a module") };
}

export function runEvent(value: unknown): RunEvent {
  const e = object(value, "an event");
  const line = { seq: count(e.seq, "a sequence number"), ts: text(e.ts, "a timestamp") };
  const subtask = () => text(e.subtask_id, "a subtask id");
  const attempt = () => count(e.attempt, "an attempt");
  switch (e.kind) {
    case "run_started":
      return {
        ...line,
        kind: "run_started",
        runId: text(e.run_id, "a run id"),
        mode: oneOf(e.gate_mode, ["on", "observe", "off"] as const, "a gate mode"),
        ...(e.autonomy === "level5" ? { rulesDecide: true } : {}),
      };
    case "decomposed":
      return {
        ...line,
        kind: "decomposed",
        model: text(e.model, "a model"),
        subtasks: count(e.subtasks, "a subtask count"),
        interfaceNodes: list(e.interface_nodes, "interface nodes").map((n) => text(n, "a node")),
        components:
          e.components === undefined || e.components === null
            ? null
            : list(e.components, "the plan's components").map(planComponent),
      };
    case "parts_released":
      return {
        ...line,
        kind: "parts_released",
        choices: list(e.components, "the released parts").map((raw) => {
          const part = object(raw, "a released part");
          return {
            itemId: text(part.item_id, "a part's item"),
            choice: text(part.choice, "a part's choice"),
          };
        }),
      };
    case "parts_raised_again":
      return {
        ...line,
        kind: "parts_raised_again",
        cause: oneOf(e.cause, RAISED_BY, "what raised the parts again"),
        itemIds: list(e.parts, "the parts raised again").map((raw) =>
          text(object(raw, "a part raised again").item_id, "a part's new item"),
        ),
      };
    case "subtask_planned":
      return {
        ...line,
        kind: "subtask_planned",
        subtask: subtask(),
        role: text(e.assigned_role, "a role"),
      };
    case "session_ended":
      return {
        ...line,
        kind: "session_ended",
        subtask: subtask(),
        attempt: attempt(),
        sessionId: text(e.session_id, "a session id"),
        outcome: text(e.outcome, "a session outcome"),
        cause: optionalText(e.cause, "a cause"),
        sealed: e.trajectory_seal !== null && e.trajectory_seal !== undefined,
      };
    case "gate_ran": {
      const r = object(e.result, "a gate result");
      return {
        ...line,
        kind: "gate_ran",
        subtask: subtask(),
        attempt: attempt(),
        verdict: text(r.verdict, "a verdict"),
        mode: text(r.mode, "a gate mode"),
        finding: text(r.finding, "a finding"),
        failingCheck: optionalText(r.failing_check, "a check name"),
        value:
          r.numeric_output === null || r.numeric_output === undefined
            ? null
            : requireQuantity(r.numeric_output),
      };
    }
    case "gate_skipped":
      return { ...line, kind: "gate_skipped", subtask: subtask(), attempt: attempt() };
    case "review_ran": {
      const r = object(e.result, "a review result");
      return {
        ...line,
        kind: "review_ran",
        subtask: subtask(),
        attempt: attempt(),
        verdict: text(r.verdict, "a verdict"),
        finding: optionalText(r.finding, "a finding"),
        reviewerModel: optionalText(r.reviewer_model, "a model"),
        sessionId: optionalText(r.session_id, "a session id"),
        compactions: compactionCount(r.compactions),
      };
    }
    case "review_unavailable":
      return {
        ...line,
        kind: "review_unavailable",
        subtask: subtask(),
        attempt: attempt(),
        cause: text(e.cause, "a cause"),
        detail: optionalText(e.detail, "a detail"),
        reviewerModel: optionalText(e.reviewer_model, "a model"),
        compactions: compactionCount(e.compactions),
      };
    case "attempt_rejected": {
      const f = object(e.finding, "a finding");
      return {
        ...line,
        kind: "attempt_rejected",
        subtask: subtask(),
        attempt: attempt(),
        findingSource: text(f.source, "a finding's source"),
        finding: text(f.text, "a finding"),
      };
    }
    case "escalated":
      return {
        ...line,
        kind: "escalated",
        subtask: subtask(),
        itemId: text(e.item_id, "an item id"),
      };
    case "merged":
      return {
        ...line,
        kind: "merged",
        subtask: subtask(),
        attempt: attempt(),
        mergeCommit: optionalText(e.merge_commit, "a commit"),
      };
    case "integration_gate_ran": {
      const r = object(e.result, "a gate result");
      return {
        ...line,
        kind: "integration_gate_ran",
        verdict: text(r.verdict, "a verdict"),
        mode: text(r.mode, "a gate mode"),
      };
    }
    case "integration_gate_skipped":
      return { ...line, kind: "integration_gate_skipped", reason: text(e.reason, "a reason") };
    case "stage_entered":
      return {
        ...line,
        kind: "stage_entered",
        subtask: subtask(),
        attempt: attempt(),
        stage: text(e.stage, "a stage"),
      };
    case "completion_declared":
      return {
        ...line,
        kind: "completion_declared",
        subtask: subtask(),
        attempt: attempt(),
        modules: list(e.modules, "modules").map((m) => text(m, "a module")),
      };
    case "module_completed":
      return {
        ...line,
        kind: "module_completed",
        subtask: subtask(),
        declaredBy: text(e.declared_by, "a subtask id"),
        attempt: attempt(),
      };
    case "contract_pairs_planned":
      return {
        ...line,
        kind: "contract_pairs_planned",
        pairs: list(e.pairs, "contract pairs").map(contractPair),
      };
    case "contract_tested": {
      const r = object(e.result, "a contract result");
      return {
        ...line,
        kind: "contract_tested",
        pair: contractPair(r.pair),
        outcome: text(r.outcome, "an outcome"),
        first: flag(e.first, "whether it is the pair's first"),
      };
    }
    case "integration_state_issued":
      return {
        ...line,
        kind: "integration_state_issued",
        subtask: subtask(),
        attempt: attempt(),
        length: count(e.length, "a length"),
      };
    case "dispute_recorded": {
      const p = object(e.position, "a disputed position");
      return {
        ...line,
        kind: "dispute_recorded",
        subtask: subtask(),
        attempt: attempt(),
        node: text(p.node_id, "a node id"),
        quantity: text(p.name, "a quantity's name"),
        proposed: requireQuantity({ value: p.value, unit: p.unit }),
        reason: text(e.reason, "a dispute's reason"),
      };
    }
    // Of a ruling, only the names, the level and the revision sizing's value was read at: the
    // value itself, its source and its writer are never read (the queue item shows the value).
    case "arbitration_decided": {
      const c = object(e.conflict, "a disputed quantity");
      return {
        ...line,
        kind: "arbitration_decided",
        subtask: subtask(),
        attempt: attempt(),
        node: text(c.node_id, "a node id"),
        quantity: text(c.quantity, "a quantity's name"),
        level: oneOf(e.level, LEVELS, "a ruling's level"),
        heldRevision: count(object(e.held, "sizing's position").revision, "a revision"),
      };
    }
    // Of a contract's clause, its names, its level and how many nodes fail it: never a value.
    case "contract_ruled": {
      const c = object(e.conflict, "a contract clause");
      return {
        ...line,
        kind: "contract_ruled",
        interface: text(c.interface, "an interface"),
        quantity: optionalText(c.quantity, "a quantity's name"),
        level: oneOf(e.level, LEVELS, "a ruling's level"),
        failing: list(e.found, "the failing nodes").length,
      };
    }
    case "contract_item_raised":
      return { ...line, kind: "contract_item_raised", itemId: text(e.item_id, "an item id") };
    case "attempt_returned":
      return {
        ...line,
        kind: "attempt_returned",
        subtask: subtask(),
        attempt: attempt(),
        itemId: text(e.item_id, "an item id"),
      };
    case "subtask_reopened":
      return {
        ...line,
        kind: "subtask_reopened",
        subtask: subtask(),
        attempt: attempt(),
        itemId: e.cause === undefined ? text(e.item_id, "an item id") : null,
        owed: e.cause === undefined ? 0 : list(e.owed, "the owed edges").length,
        mergeCommit: text(e.merge_commit, "a commit"),
      };
    case "follow_up_ended":
      return {
        ...line,
        kind: "follow_up_ended",
        subtask: subtask(),
        attempt: attempt(),
        why: text(e.why, "why a follow-up ended"),
      };
    case "sign_offs_raised":
      return {
        ...line,
        kind: "sign_offs_raised",
        subtask: subtask(),
        attempt: attempt(),
        raised: list(e.raised, "the items raised").map(raisedSignature),
      };
    case "sign_off_raised_again": {
      const raised = raisedSignature(e.raised);
      return {
        ...line,
        kind: "sign_off_raised_again",
        subtask: subtask(),
        attempt: attempt(),
        found: oneOf(e.found, ["merge", "completion"] as const, "where it was found"),
        itemId: raised.itemId,
        module: raised.module,
      };
    }
    case "no_follow_up_owed":
      return { ...line, kind: "no_follow_up_owed" };
    case "sign_off_fix_ended":
      return {
        ...line,
        kind: "sign_off_fix_ended",
        subtask: subtask(),
        attempt: attempt(),
        why: text(e.why, "why a fix ended"),
      };
    case "subtask_rejected":
      return {
        ...line,
        kind: "subtask_rejected",
        subtask: subtask(),
        attempt: attempt(),
        by: oneOf(e.by, REJECTED_BY, "what ended a subtask"),
        itemId: optionalText(e.item_id, "an item id"),
      };
    case "dispatch_held":
      return {
        ...line,
        kind: "dispatch_held",
        subtask: subtask(),
        producer: text(e.producer, "a producing subtask"),
        itemId: text(e.item_id, "an item id"),
        interfaces: list(e.interfaces, "interfaces").map((i) => text(i, "an interface")),
      };
    case "dispatch_released":
      return {
        ...line,
        kind: "dispatch_released",
        subtask: subtask(),
        producer: text(e.producer, "a producing subtask"),
        itemId: text(e.item_id, "an item id"),
        outcome: oneOf(e.outcome, RELEASED_HOW, "how a hold was let go"),
      };
    case "design_pairs_planned":
      return {
        ...line,
        kind: "design_pairs_planned",
        pairs: list(e.pairs, "design pairs").map(designPair),
        mutual: e.mutual === undefined ? [] : list(e.mutual, "design namings").map(designPair),
        misordered:
          e.misordered === undefined
            ? []
            : list(e.misordered, "suspected misorders").map(designPair),
      };
    case "builder_held":
      return {
        ...line,
        kind: "builder_held",
        subtask: subtask(),
        designer: text(e.designer, "a designing subtask"),
        nodes: list(e.nodes, "a design's nodes").map((n) => text(n, "a node")),
        why: oneOf(e.why, BUILDER_HELD_WHY, "why a builder is held"),
        itemId: optionalText(e.item_id, "an item id"),
        chain:
          e.chain === undefined
            ? null
            : list(e.chain, "a chain of designers").map((c) => text(c, "a designing subtask")),
      };
    case "builder_released":
      return {
        ...line,
        kind: "builder_released",
        subtask: subtask(),
        designer: text(e.designer, "a designing subtask"),
        nodes: list(e.nodes, "a design's nodes").map((n) => text(n, "a node")),
      };
    case "decision_taken":
      return {
        ...line,
        kind: "decision_taken",
        subtask: optionalText(e.subtask_id, "a subtask id"),
        itemId: text(e.item_id, "an item id"),
        verb: optionalText(e.verb, "a verb"),
        position: optionalText(e.position, "a position"),
        note: optionalText(e.note, "a note"),
        resolvedBy: text(e.resolved_by, "who decided"),
        acts: flag(e.acts, "whether a decision acts"),
        held: optionalText(e.why_not, "why a decision does not act") === "held_os_layer_off",
      };
    case "rule_applied":
      return {
        ...line,
        kind: "rule_applied",
        rule: text(e.rule, "a rule"),
        subtask: optionalText(e.subtask_id, "a subtask id"),
        itemId: optionalText(e.item_id, "an item id"),
        verb: optionalText(e.verb, "a verb"),
        position: optionalText(e.position, "a position"),
        detail: text(e.detail, "a rule's detail"),
      };
    case "subtask_restarted":
      return {
        ...line,
        kind: "subtask_restarted",
        subtask: subtask(),
        successor: text(e.successor, "a subtask id"),
        number: count(e.number, "a restart's number"),
        by: text(e.by, "who restarted a module"),
        alsoReplaced: list(e.superseded, "the tasks replaced with it").map((raw) => {
          const one = object(raw, "a task replaced");
          return {
            subtask: text(one.subtask_id, "a subtask id"),
            successor: text(one.successor, "a subtask id"),
          };
        }),
      };
    case "halted":
      return {
        ...line,
        kind: "halted",
        reason: text(e.reason, "a halt reason"),
        detail: text(e.detail, "a detail"),
      };
    case "resumed":
      return { ...line, kind: "resumed", subtask: subtask() };
    case "incident":
      return {
        ...line,
        kind: "incident",
        subtask: optionalText(e.subtask_id, "a subtask id"),
        cause: text(e.cause, "an incident's cause"),
        detail: text(e.detail, "a detail"),
      };
    case "design_review_ran":
      return {
        ...line,
        kind: "design_review_ran",
        heldItem: optionalText(e.held_item, "an item id"),
      };
    default:
      return { ...line, kind: "other", recorded: text(e.kind, "an event kind") };
  }
}

/**
 * Who decided a queue item, by the log: ``rule`` where a fixed rule signed the decision taken,
 * ``person`` where another name signed it, ``null`` where no decision on it was taken. A rule's
 * line alone decides nothing: it is written before the decision, which may never have come.
 */
export function decidedBy(
  events: readonly RunEvent[],
  itemId: string | null,
): "rule" | "person" | null {
  if (itemId === null) return null;
  const taken = events.findLast((e) => e.kind === "decision_taken" && e.itemId === itemId);
  if (taken?.kind === "decision_taken")
    return taken.resolvedBy === RULES_SIGN_AS ? "rule" : "person";
  return null;
}

type RuleLine = Extract<RunEvent, { kind: "rule_applied" }>;

/**
 * Whether a rule's line took effect. It is written before its decision, so a run stopped between
 * the two, or a decision the queue refused, leaves a line that did nothing: one on an item counts
 * only where the decision taken last on it is that rule's own, by who signed it, its verb, its
 * position and, for a reject, the note that names the rule. The harness's own reading of its log.
 */
export function ruleTookEffect(events: readonly RunEvent[], line: RuleLine): boolean {
  if (line.itemId === null) return true;
  const taken = events.findLast((e) => e.kind === "decision_taken" && e.itemId === line.itemId);
  return (
    taken?.kind === "decision_taken" &&
    taken.resolvedBy === RULES_SIGN_AS &&
    taken.verb === line.verb &&
    taken.position === line.position &&
    (taken.verb !== "reject" || taken.note === `level 5 rule: ${line.rule}`)
  );
}

/**
 * The design tasks a fixed rule accepted into the design although no review passed their last try,
 * in the log's order. A result reports a run that holds one apart from one whose every module
 * passed. Counted as the harness counts them; a Python test reads the same log as this one's.
 */
export function unapprovedModules(events: readonly RunEvent[]): readonly string[] {
  const merged = new Set(events.flatMap((e) => (e.kind === "merged" ? [e.subtask] : [])));
  const found = events.flatMap((e) =>
    e.kind === "rule_applied" &&
    e.rule === "merge_unapproved" &&
    e.subtask !== null &&
    merged.has(e.subtask) &&
    ruleTookEffect(events, e)
      ? [e.subtask]
      : [],
  );
  return [...new Set(found)];
}

/** Each design task started again, by its id, with the id that took its place. */
export function successors(events: readonly RunEvent[]): ReadonlyMap<string, string> {
  return new Map(
    events.flatMap((e) =>
      e.kind === "subtask_restarted"
        ? [e, ...e.alsoReplaced].map((r) => [r.subtask, r.successor] as const)
        : [],
    ),
  );
}

/** The attempt a line names, when it names one. */
export function attemptOf(event: RunEvent): { subtask: string; attempt: number } | null {
  return "attempt" in event && "subtask" in event
    ? { subtask: event.subtask, attempt: event.attempt }
    : null;
}

/** The time the run's first line, its run_started, was written. */
export function startedAt(events: readonly RunEvent[]): string | null {
  return events.find((e) => e.kind === "run_started")?.ts ?? null;
}
