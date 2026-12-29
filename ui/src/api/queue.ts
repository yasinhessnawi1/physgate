/**
 * The approval queue as the server sends it, and the one request the app sends that acts.
 *
 * The listing is ``physgate queue list``'s own record: the open items and every decision with
 * its mark. An item view is one item as a person is shown it, with its line's digest and each
 * trajectory held to its seal; a decision sends both back, and the server checks them again.
 * Each guard checks the fields the view shows; a record of another shape is refused whole.
 */
import { requireQuantity } from "../design/quantity";
import type { Quantity } from "../design/quantity";
import {
  count,
  flag,
  list,
  object,
  oneOf,
  optionalCount,
  optionalText,
  seconds,
  text,
} from "./check";
import { ShapeError } from "./client";

export const SOURCES = [
  "gate_escalation",
  "repair_budget_exhausted",
  "review_unavailable",
  "review_blocked",
  "arbitration",
  "escalation_decision",
  "contract",
  "plan_review",
  "parts",
  "sign_off",
  "drawing_release",
  "bom_line",
] as const;
export type QueueSource = (typeof SOURCES)[number];

/**
 * The sources of an item a command raises after its run's end, which may link no transcript: it
 * binds a file's bytes or a check's verdict, which no session gave, and an approve of one that
 * links none binds the item's digest alone. The server's own set of the same name.
 */
export const AFTER_RUN_SOURCES: readonly QueueSource[] = ["drawing_release", "bom_line"];

/**
 * The sources of an item whose approve must say why, in its note: a blocked review, whose open
 * check the person then decides, and a failing line of the bill of materials, taken as it is.
 * The server refuses an approve of either without one.
 */
export const APPROVE_NEEDS_REASON: readonly QueueSource[] = ["review_blocked", "bom_line"];

/**
 * ``release`` and ``end_run``: the plan's item, which lets a held run dispatch or ends it.
 * ``sign``: a sign-off item, whose approve signs the values it shows (ARCH-130).
 */
export const ON_APPROVE = ["merge_attempt", "release", "sign", "record_only"] as const;
/** ``reopen_fix``: a sign-off item, whose reject orders the module's one fix (ARCH-130). */
export const ON_REJECT = [
  "retry",
  "fix",
  "end_subtask",
  "end_run",
  "reopen_fix",
  "record_only",
] as const;
export const WHY_RECORD_ONLY = [
  "gate",
  "change_check",
  "reading",
  "session_limit",
  "indicator_in_history",
  "scan_hit",
  "source",
  "legacy",
] as const;
/** The positions an arbitration item offers, in the order it states them. */
export const POSITIONS = ["sizing", "domain"] as const;
/** The positions a failed contract's item offers, in the order it states them: whose merged work stands. */
export const CONTRACT_POSITIONS = ["producer", "consumer"] as const;
/**
 * The positions a part's item offers (ARCH-122), in the order it states them: the person has the
 * part and states its values, makes it and states what it must meet, or has it found.
 */
export const PARTS_POSITIONS = ["have", "make", "find"] as const;
/**
 * What choosing a position does: order the next attempt to the graph's value, order the one fix to
 * it, end the subtask, resize (the subtask waits for sizing's closing pass to write the domain's
 * value), or record the decision only; on a part's item, declare (what the person stated of it is
 * written as fixed) or find (it is sourced and sized as before).
 */
export const ON_CHOOSE = [
  "retry",
  "fix",
  "end_subtask",
  "resize",
  "reopen",
  "record_only",
  "declare",
  "find",
] as const;
export type PartsPosition = (typeof PARTS_POSITIONS)[number];
export type Position =
  (typeof POSITIONS)[number] | (typeof CONTRACT_POSITIONS)[number] | PartsPosition;
export type OnChoose = (typeof ON_CHOOSE)[number];
export type OnApprove = (typeof ON_APPROVE)[number];
export type OnReject = (typeof ON_REJECT)[number];
export type WhyRecordOnly = (typeof WHY_RECORD_ONLY)[number];

/**
 * What each verb will do to an item, as the run that listed it computed it from its record.
 * Only a run that acts on decisions writes it; an item without one is decided and recorded, and
 * nothing in the run acts on it.
 */
export interface Consequence {
  /**
   * The item's own source: a decision on a drawing or on a line of the bill of materials changes
   * nothing in the run, and still does something, which the words say.
   */
  readonly source?: QueueSource;
  readonly attempt: number | null;
  readonly attemptCommit: string | null;
  readonly onApprove: OnApprove;
  readonly onReject: OnReject;
  readonly whyRecordOnly: WhyRecordOnly | null;
  /** Every reward-hacking indicator a review of the subtask confirmed: which attempt, which kind. */
  readonly confirmedIndicators: readonly {
    readonly attempt: number;
    readonly kind: string;
    /** The module's round the attempt was in, before a restart; absent for the present round. */
    readonly round?: number;
  }[];
  /** How many hits the scan before review found, for an item whose review never judged them. */
  readonly scanHits: number;
  /**
   * The attempt each of those hits is from, in the item's order; ``null`` for every hit of an
   * item listed before hits named their attempt.
   */
  readonly scanHitAttempts: readonly (number | null)[];
  /** The round each of those hits is from, in the same order; absent where none names one. */
  readonly scanHitRounds?: readonly (number | null)[];
  /** Each earlier attempt no review judged itself, and the later attempt whose review judged its hits. */
  readonly judgedEarlier: readonly { readonly attempt: number; readonly judgedBy: number }[];
  /** What choosing each position does, on an item that offers positions; ``null`` otherwise. */
  readonly onChoose: Readonly<Partial<Record<Position, OnChoose>>> | null;
}

/** The positions each kind of item offers; no other kind offers any. */
const OFFERED: Readonly<Partial<Record<QueueSource, readonly Position[]>>> = {
  arbitration: POSITIONS,
  contract: CONTRACT_POSITIONS,
  parts: PARTS_POSITIONS,
};

/** The positions an item of ``source`` offers, in its order; none for any other kind. */
export function offeredPositions(source: QueueSource): readonly Position[] {
  return OFFERED[source] ?? [];
}

/**
 * The positions an item states, held to its kind's set: any other shape is refused. As the queue's
 * own model holds it: only an arbitration, a failed contract's or a part's item states them, and one that
 * says what its verbs do must say what choosing each position does. The order is the kind's, as
 * read here: the server's routes write every object's keys sorted, so the order the queue's line
 * holds them in does not reach the page, and the set is what is held.
 */
function onChoose(
  value: unknown,
  source: QueueSource,
): Readonly<Partial<Record<Position, OnChoose>>> | null {
  const offered = OFFERED[source];
  if (value === undefined || value === null) {
    if (offered !== undefined) throw new ShapeError(`a ${source} item's positions`);
    return null;
  }
  if (offered === undefined) throw new ShapeError("positions on an item of another kind");
  const stated = object(value, "what choosing each position does");
  const keys = Object.keys(stated);
  if (keys.length !== offered.length || !offered.every((p) => keys.includes(p)))
    throw new ShapeError("an item's positions");
  return Object.fromEntries(
    offered.map((p) => [p, oneOf(stated[p], ON_CHOOSE, `what choosing ${p} does`)]),
  );
}

/** A hit's attempt: absent on an item listed before hits named it, and otherwise one or more. */
function attemptOf(value: unknown): number | null {
  if (value === undefined) return null;
  const attempt = count(value, "a hit's attempt");
  if (attempt < 1) throw new ShapeError("a hit's attempt");
  return attempt;
}

/** The module's round an attempt was in: named only for one before a restart. */
function roundOf(value: unknown): number | null {
  if (value === undefined || value === null) return null;
  const round = count(value, "a round");
  if (round < 1) throw new ShapeError("a round");
  return round;
}

function consequence(value: unknown, source: QueueSource): Consequence | null {
  if (value === undefined || value === null) return null;
  const c = object(value, "an item's consequence");
  const commit = optionalText(c.attempt_commit, "an attempt's commit");
  if (commit !== null && !/^[0-9a-f]{40}$/.test(commit))
    throw new ShapeError("an attempt's commit");
  const rounds = list(c.scan_hits, "the scan's hits").map((raw) =>
    roundOf(object(raw, "a scan hit").round),
  );
  return {
    source,
    attempt: optionalCount(c.attempt, "the attempt an item concerns"),
    attemptCommit: commit,
    onApprove: oneOf(c.on_approve, ON_APPROVE, "what approve does"),
    onReject: oneOf(c.on_reject, ON_REJECT, "what reject does"),
    whyRecordOnly:
      c.why_record_only === null || c.why_record_only === undefined
        ? null
        : oneOf(c.why_record_only, WHY_RECORD_ONLY, "why approve records only"),
    confirmedIndicators: list(c.confirmed_indicators, "the confirmed indicators").map((raw) => {
      const i = object(raw, "a confirmed indicator");
      return {
        attempt: count(i.attempt, "an indicator's attempt"),
        kind: text(i.kind, "an indicator's kind"),
        ...(roundOf(i.round) === null ? {} : { round: count(i.round, "a round") }),
      };
    }),
    scanHits: list(c.scan_hits, "the scan's hits").length,
    scanHitAttempts: list(c.scan_hits, "the scan's hits").map((raw) =>
      attemptOf(object(raw, "a scan hit").attempt),
    ),
    ...(rounds.some((round) => round !== null) ? { scanHitRounds: rounds } : {}),
    judgedEarlier:
      c.judged_earlier === undefined
        ? []
        : list(c.judged_earlier, "the earlier attempts a review judged").map((raw) => {
            const j = object(raw, "an earlier attempt a review judged");
            const attempt = count(j.attempt, "an earlier attempt");
            const judgedBy = count(j.judged_by, "the review that judged it");
            if (attempt < 1 || judgedBy <= attempt)
              throw new ShapeError("an earlier attempt is judged by the review of a later one");
            return { attempt, judgedBy };
          }),
    onChoose: onChoose(c.on_choose, source),
  };
}

export interface CitedQuantity {
  readonly nodeId: string;
  readonly name: string;
  readonly q: Quantity;
}

/** Why a value no specification gave may be assumed, by the names the record uses. */
export const ASSUMPTION_BASES = ["source", "conservative_bound", "deferred_measurement"] as const;

/** One value an attempt assumed, as its reviewer was shown it. */
export interface StatedAssumption extends CitedQuantity {
  readonly basis: (typeof ASSUMPTION_BASES)[number];
  readonly reason: string;
  /** The test that will confirm or refute it, where the record names one. */
  readonly acceptanceTest: string | null;
}

/** A round of the item's module before a restart put the present one in its place. */
export interface EarlierRound {
  readonly round: number;
  readonly attempts: number;
  readonly restartedBy: string;
  /** What the restart was told to change, quoted as the record holds it. */
  readonly change: string;
  readonly decisions: readonly {
    readonly itemId: string;
    readonly verb: "approve" | "reject" | "choose" | null;
    readonly note: string | null;
    readonly resolvedBy: string;
  }[];
}

export interface QueueItem {
  readonly itemId: string;
  readonly ts: string;
  readonly runId: string;
  readonly subtaskId: string;
  readonly source: QueueSource;
  readonly decisionRequired: string;
  readonly artefactDiff: string;
  readonly triggeringFinding: string;
  readonly quantities: readonly CitedQuantity[];
  readonly trajectories: readonly string[];
  /** What each verb will do; ``null`` on an item no run that acts on decisions listed. */
  readonly consequence: Consequence | null;
  /** Every value the attempt assumed: an approve that merges it takes each one in. */
  readonly assumptions?: readonly StatedAssumption[];
  /** The module's rounds before its restarts, oldest first. */
  readonly earlierRounds?: readonly EarlierRound[];
}

function assumption(raw: unknown): StatedAssumption {
  const a = object(raw, "an assumed value");
  const assumed = object(a.assumed, "why a value was assumed");
  return {
    nodeId: text(a.node_id, "a node id"),
    name: text(a.quantity, "a quantity's name"),
    q: requireQuantity({ value: a.value, unit: a.unit }),
    basis: oneOf(assumed.basis, ASSUMPTION_BASES, "what an assumption rests on"),
    reason: text(assumed.reason, "an assumption's reason"),
    acceptanceTest: optionalText(assumed.acceptance_test, "an assumption's test"),
  };
}

function earlierRound(raw: unknown): EarlierRound {
  const r = object(raw, "an earlier round");
  const round = count(r.round, "a round");
  if (round < 1) throw new ShapeError("a round");
  return {
    round,
    attempts: count(r.attempts, "a round's attempts"),
    restartedBy: text(r.restarted_by, "who started a module again"),
    change: text(r.change, "what a restart was told to change"),
    decisions: list(r.decisions, "a round's decisions").map((value) => {
      const d = object(value, "a decision of an earlier round");
      return {
        itemId: text(d.item_id, "an item id"),
        verb:
          d.verb === null
            ? null
            : oneOf(d.verb, ["approve", "reject", "choose"] as const, "a decision's verb"),
        note: optionalText(d.note, "a decision's note"),
        resolvedBy: text(d.resolved_by, "who decided"),
      };
    }),
  };
}

export function queueItem(value: unknown): QueueItem {
  const item = object(value, "a queue item");
  const source = oneOf(item.source, SOURCES, "a queue source");
  return {
    itemId: text(item.item_id, "an item id"),
    ts: text(item.ts, "a time"),
    runId: text(item.run_id, "a run id"),
    subtaskId: text(item.subtask_id, "a subtask id"),
    source,
    decisionRequired: text(item.decision_required, "the decision required"),
    artefactDiff: text(item.artefact_diff, "an artefact diff"),
    triggeringFinding: text(item.triggering_finding, "a triggering finding"),
    quantities: list(item.quantities, "the quantities").map((raw) => {
      const cited = object(raw, "a cited quantity");
      return {
        nodeId: text(cited.node_id, "a node id"),
        name: text(cited.name, "a quantity's name"),
        q: requireQuantity({ value: cited.value, unit: cited.unit }),
      };
    }),
    trajectories: list(item.trajectories, "the trajectories").map((raw) =>
      text(raw, "a trajectory link"),
    ),
    consequence: consequence(item.consequence, source),
    ...(item.assumptions === undefined
      ? {}
      : { assumptions: list(item.assumptions, "the assumed values").map(assumption) }),
    ...(item.earlier_rounds === undefined || item.earlier_rounds === null
      ? {}
      : { earlierRounds: list(item.earlier_rounds, "the earlier rounds").map(earlierRound) }),
  };
}

export const EFFECTS = [
  "merge",
  "sign",
  "retry",
  "fix",
  "end_subtask",
  "resize",
  "reopen",
  "release",
  "end_run",
  "declare",
  "find",
  "none",
] as const;
export type Effect = (typeof EFFECTS)[number];

/** What the run did with a decision, from its own record; absent until it takes it. */
export interface Taken {
  readonly effect: Effect;
  readonly acts: boolean;
  /** Why it did not act, in the record's own words. */
  readonly whyNot: string | null;
  /** The operator who confirmed a held decision on the command line, if one did. */
  readonly confirmedBy: string | null;
  /** A reject that ended the subtask in place of the session it would order, because that
   * session's reviewer could not have read what it would be told whole. */
  readonly orderTooLong: boolean;
  /** ``false`` where the decision acts as a reopen and no reopening of the module is on the
   * record: the run has not written it yet, or a record an earlier version made ends there. */
  readonly reopened?: boolean;
}

export interface Decided {
  readonly itemId: string;
  readonly ts: string;
  readonly decision: string;
  readonly resolvedBy: string;
  /** The queue's own mark for a decision written while a session ran, word for word. */
  readonly flag: string | null;
  readonly taken: Taken | null;
  /** From when the server showed the view to the decision; ``null`` with no view on record. */
  readonly reviewTime: Quantity | null;
  /** Written over a minute after its view was shown: the record logs a decomposition defect. */
  readonly decompositionDefect: boolean;
  /** The position a choice named; ``null`` for approve, reject and a free-text decision. */
  readonly position?: Position | null;
  /** What a choice of have or make stated of a part; ``null`` for every other decision. */
  readonly parts?: StatedPart | null;
}

/** One value a person states of a part: a finite number with its unit, never a bare number. */
export interface DeclaredValue {
  readonly value: number;
  readonly unit: string;
}

/** What a choice of have or make states of a part: its values by name, and a made part's texts. */
export interface StatedPart {
  readonly declared: Readonly<Record<string, DeclaredValue>>;
  readonly texts: readonly string[];
}

/** Every position any kind of item offers, as a decision's line may name it. */
const ALL_POSITIONS: readonly Position[] = [
  ...POSITIONS,
  ...CONTRACT_POSITIONS,
  ...PARTS_POSITIONS,
];

function statedPart(value: unknown): StatedPart | null {
  if (value === undefined || value === null) return null;
  const p = object(value, "what a decision stated of a part");
  const declared = object(p.declared, "a part's stated values");
  return {
    declared: Object.fromEntries(
      Object.entries(declared).map(([name, raw]) => {
        const v = object(raw, "a part's stated value");
        if (typeof v.value !== "number" || !Number.isFinite(v.value))
          throw new ShapeError("a part's stated value is a finite number");
        return [name, { value: v.value, unit: text(v.unit, "a stated value's unit") }];
      }),
    ),
    texts: list(p.texts, "a made part's texts").map((t) => text(t, "a made part's text")),
  };
}

function taken(value: unknown): Taken | null {
  if (value === undefined || value === null) return null;
  const t = object(value, "what the run did with a decision");
  return {
    effect: oneOf(t.effect, EFFECTS, "a decision's effect"),
    acts: flag(t.acts, "whether a decision acted"),
    whyNot: optionalText(t.why_not, "why a decision did not act"),
    confirmedBy: optionalText(t.confirmed_by, "who confirmed a decision"),
    orderTooLong: flag(t.order_too_long, "whether a reject's order was too long to review"),
    ...(t.reopened === undefined
      ? {}
      : { reopened: flag(t.reopened, "whether the module was reopened") }),
  };
}

function reviewTime(value: unknown): Quantity | null {
  if (value === null || value === undefined) return null;
  const q = object(value, "a review time");
  return { value: seconds(q.value, "a review time"), unit: oneOf(q.unit, ["s"], "seconds") };
}

function decided(value: unknown): Decided {
  const d = object(value, "a decision");
  return {
    itemId: text(d.item_id, "an item id"),
    ts: text(d.ts, "a time"),
    decision: text(d.decision, "a decision"),
    resolvedBy: text(d.resolved_by, "who decided"),
    flag: optionalText(d.flag, "a decision's mark"),
    taken: taken(d.taken),
    reviewTime: reviewTime(d.review_time),
    decompositionDefect: d.decomposition_defect === true,
    position:
      d.position === undefined || d.position === null
        ? null
        : oneOf(d.position, ALL_POSITIONS, "a decision's position"),
    parts: statedPart(d.parts),
  };
}

export interface QueueListing {
  readonly open: readonly QueueItem[];
  readonly decided: readonly Decided[];
}

export function queueListing(value: unknown): QueueListing {
  const listing = object(value, "a queue listing");
  return {
    open: list(listing.open, "the open items").map(queueItem),
    decided: list(listing.decided, "the decisions").map(decided),
  };
}

/** The key an item's link to the decomposition's stream reads as, in place of a session's id. */
export const DECOMPOSITION_STREAM = "decomposition/stdout.jsonl";

/** The key a link to a later round's stream reads as: round 2 to 9 of the decomposition. */
const ROUND_STREAM = /^decomposition\/round-([2-9])\/stdout\.jsonl$/;

/** Where the server serves a trajectory an item links: a session's, the decomposition's, or a round's. */
export function trajectoryPath(base: string, sessionId: string): string {
  if (sessionId === DECOMPOSITION_STREAM) return `${base}/trajectories/decomposition`;
  const round = ROUND_STREAM.exec(sessionId)?.[1];
  return round !== undefined
    ? `${base}/trajectories/decomposition/${round}`
    : `${base}/trajectories/${encodeURIComponent(sessionId)}`;
}

export const STATUSES = [
  "holds",
  "tampered",
  "missing",
  "no_seal",
  "not_in_this_run",
  "too_large",
] as const;
export type TrajectoryStatus = (typeof STATUSES)[number];

export interface TrajectoryView {
  readonly link: string;
  readonly sessionId: string | null;
  readonly status: TrajectoryStatus;
}

export interface ItemView {
  readonly position: number;
  readonly item: QueueItem;
  readonly itemSha256: string;
  readonly open: boolean;
  readonly trajectories: readonly TrajectoryView[];
  /** The id the server stamped this view under, which a decision on it sends back; never a time. */
  readonly viewId: string | null;
}

const DIGEST = /^[0-9a-f]{64}$/;

export function itemView(value: unknown): ItemView {
  const view = object(value, "an item view");
  const digest = text(view.item_sha256, "an item digest");
  if (!DIGEST.test(digest)) throw new ShapeError("an item digest");
  return {
    position: count(view.position, "an item position"),
    item: queueItem(view.item),
    itemSha256: digest,
    open: flag(view.open, "whether the item is open"),
    trajectories: list(view.trajectories, "the trajectories").map((raw) => {
      const t = object(raw, "a trajectory");
      return {
        link: text(t.link, "a trajectory link"),
        sessionId: optionalText(t.session_id, "a session id"),
        status: oneOf(t.status, STATUSES, "a seal status"),
      };
    }),
    viewId: optionalText(view.view_id, "a view id"),
  };
}

export type Verb = "approve" | "reject" | "choose";

/**
 * The characters Python's ``str.strip()`` removes (those for which ``str.isspace()`` is true),
 * as code points. A note made only of these is blank to the server, so it is blank here, and
 * nothing else is: JavaScript's ``trim`` would also strip U+FEFF and keep U+001C–U+001F and U+0085,
 * and the confirmation would then show a different decision from the one written. A Python test
 * holds this list to the interpreter's own set.
 */
export const PYTHON_WHITESPACE: ReadonlySet<number> = new Set([
  0x0009, 0x000a, 0x000b, 0x000c, 0x000d, 0x001c, 0x001d, 0x001e, 0x001f, 0x0020, 0x0085, 0x00a0,
  0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a,
  0x2028, 0x2029, 0x202f, 0x205f, 0x3000,
]);

/** Whether ``note`` is blank as the server judges it: nothing but Python's whitespace. */
export function isBlank(note: string): boolean {
  for (const char of note) {
    if (!PYTHON_WHITESPACE.has(char.codePointAt(0) ?? -1)) return false;
  }
  return true;
}

/**
 * The decision as recorded, exactly as the queue's own ``decision_text`` makes it: the verb, the
 * position a choice names, and the note after a colon when there is one. ``null`` for a rejection
 * without a note or a choice without a position, which the server refuses too.
 */
export function decisionText(verb: Verb, note: string, position?: Position): string | null {
  if ((verb === "choose") !== (position !== undefined)) return null;
  const said = position === undefined ? verb : `${verb} ${position}`;
  if (isBlank(note)) return verb === "reject" ? null : said;
  return `${said}: ${note}`;
}

export interface Resolved {
  readonly itemId: string;
  readonly ts: string;
  readonly decision: string;
  readonly resolvedBy: string;
}

export function resolved(value: unknown): Resolved {
  const r = object(object(value, "a recorded decision").resolved, "a recorded decision");
  return {
    itemId: text(r.item_id, "an item id"),
    ts: text(r.ts, "a time"),
    decision: text(r.decision, "a decision"),
    resolvedBy: text(r.resolved_by, "who decided"),
  };
}

/**
 * The body of a decision on a part: choose, the position, no note, what the choice states of the
 * part (have and make only; find states nothing), what was shown and the view's id. The server
 * holds it to the queue's own rules again and is the authority on it.
 */
export function partsRequest(
  view: ItemView,
  position: PartsPosition,
  stated: StatedPart | null,
): string {
  return JSON.stringify({
    item_id: view.item.itemId,
    verb: "choose",
    position,
    note: "",
    ...(stated === null ? {} : { parts: stated }),
    shown: {
      item_sha256: view.itemSha256,
      trajectories: view.trajectories.map((t) => t.status),
    },
    ...(view.viewId === null ? {} : { view_id: view.viewId }),
  });
}

/**
 * The body of a decision request: the item, the verb, its position and note, what was shown, and
 * the id the server stamped the view under. No time: when it was shown is the server's own record.
 */
export function decisionRequest(
  view: ItemView,
  verb: Verb,
  note: string,
  position?: Position,
): string {
  return JSON.stringify({
    item_id: view.item.itemId,
    verb,
    ...(position === undefined ? {} : { position }),
    note,
    shown: {
      item_sha256: view.itemSha256,
      trajectories: view.trajectories.map((t) => t.status),
    },
    ...(view.viewId === null ? {} : { view_id: view.viewId }),
  });
}
