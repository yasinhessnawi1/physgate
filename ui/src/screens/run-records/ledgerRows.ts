/**
 * The task ledger folded to one row per subtask, in the order the run planned them. The ledger
 * writes a new line at every step of every attempt, so one subtask has many lines; a row reads
 * the latest line for what the subtask stands at, and keeps every line, in the order written, as
 * its history. A task started again is one row: the task that took its place, at its place in the
 * plan, with the lines of the rounds before it kept in the history.
 *
 * A task merged once and put back to work says so, and shows the accepted try's results until its
 * next try begins; where that next try was refused, the accepted one stands and the refused one's
 * results stand beside it.
 *
 * Every field is read from a record: the ledger's latest line, the event log (planning,
 * rejections, reviews with no verdict, escalations), the queue's listing and where the run
 * stands, which names each subtask that waits for sizing's closing pass. Nothing is inferred past them. A stage the latest attempt has not recorded reads "not
 * run" only when the attempt is over; while the run is on that attempt it reads "not yet".
 */
import { dayAndMinute } from "../../words/runs";
import { phaseOf } from "../../words/standing";
import { attemptOf, decidedBy, RULES_SIGN_AS, type RunEvent, successors } from "../../api/events";
import type { QueueListing } from "../../api/queue";
import type { LedgerLine } from "../../api/records";
import type { RunStatus } from "../../api/run";
import type { Verdict } from "../../design/components/verdict/verdict";

/** What the latest attempt recorded for one stage, the gate or the review. */
export type StageResult =
  /** The verdict the ledger recorded, the stage skipped, or a review blocked. */
  | { readonly kind: "recorded"; readonly result: Verdict | "skipped" | "blocked" }
  /** The review ran and reached no verdict: never a pass or a fail. */
  | { readonly kind: "no-verdict"; readonly cause: string }
  /** The run is on this attempt and the stage has not recorded yet. */
  | { readonly kind: "not-yet" }
  /** The attempt is over and the stage recorded nothing. */
  | { readonly kind: "not-run" }
  /** The subtask has had no attempt. */
  | { readonly kind: "no-attempt" };

/** What put a merged task back to work, or ``unsaid`` where the record names nothing. */
export type Reopening = "follow-up" | "decision" | "unsaid";

/** Where a subtask stands, from its latest record. */
export type SubtaskState =
  | {
      readonly kind: "merged";
      readonly commit: string;
      /** A later try that ended without a merge, so the earlier accepted one stands. */
      readonly stands?: { readonly accepted: number; readonly refused: number };
    }
  /** Merged once and put back to work, and not merged again. */
  | {
      readonly kind: "reopened";
      readonly accepted: number;
      /** The try it was reopened for, once it began; ``null`` while it is still to come. */
      readonly tried: number | null;
      readonly why: Reopening;
    }
  /** The usage limit stopped the run on this try, which goes on after the reset. */
  | { readonly kind: "waiting-limit"; readonly attempt: number }
  /** A person chose the domain's value, and sizing's closing pass is ordered to write it. */
  | { readonly kind: "closing-pass" }
  /** Escalated, and its queue item is open. */
  | { readonly kind: "waiting"; readonly itemId: string }
  /** Escalated, and a person decided its queue item. */
  | {
      readonly kind: "decided";
      readonly itemId: string;
      readonly decision: string;
      readonly by: string;
    }
  /** Escalated; the queue was not read, or does not list the item. */
  | { readonly kind: "sent"; readonly itemId: string }
  /** An attempt was rejected and the run's next step is this subtask's next attempt. */
  | { readonly kind: "repairing"; readonly rejected: number; readonly attempt: number }
  /** The run's next step is this subtask, with no rejection before it. */
  | {
      readonly kind: "in-progress";
      readonly attempt: number;
      /** Who decided the item that ordered this try, as signed; absent where none did. */
      readonly orderedBy?: string;
    }
  /**
   * The run's next step is this subtask, but its log has been silent longer than a living run is
   * after its last line, written at ``since``: the run appears to have stopped, no end recorded.
   */
  | { readonly kind: "stopped"; readonly attempt: number; readonly since: string | null }
  /** The latest attempt was rejected and the run is not on this subtask. */
  | { readonly kind: "rejected"; readonly attempt: number }
  | { readonly kind: "not-started" }
  /** Attempted, not merged, and none of the above recorded. */
  | { readonly kind: "attempted"; readonly attempt: number };

/** One ledger line as written, with its place in the whole ledger. */
export interface HistoryLine {
  /** 1-based, counted over the whole ledger. */
  readonly position: number;
  readonly line: LedgerLine;
}

export interface SubtaskRow {
  readonly id: string;
  readonly role: string;
  /** 1-based, in the order the run planned the subtasks. */
  readonly position: number;
  readonly of: number;
  readonly state: SubtaskState;
  /** The attempts the latest line counts. */
  readonly attempts: number;
  /** The attempts a subtask gets, as the server sent it; ``null`` when it sent none. */
  readonly budget: number | null;
  /** The latest attempt's gate and review. */
  readonly gate: StageResult;
  readonly review: StageResult;
  /** The try the gate and review are of, where that is not the latest one; else ``null``. */
  readonly resultsOf: number | null;
  /** The results of the later try that was refused while an accepted one stands; else ``null``. */
  readonly refused: RefusedTry | null;
  /** Who ordered each try past the budget, in words; ``null`` where there is none. */
  readonly past: string | null;
  /** How many times the task was started again. */
  readonly restarts: number;
  readonly mergeCommit: string | null;
  readonly history: readonly HistoryLine[];
}

export interface RefusedTry {
  /** Its number, or ``null`` where the log that names it was not read. */
  readonly attempt: number | null;
  readonly gate: StageResult;
  readonly review: StageResult;
}

export interface FoldContext {
  readonly events: readonly RunEvent[];
  /** Where the run stands, or ``null`` when it was not read. */
  readonly status: RunStatus | null;
  /** The approval queue's listing, or ``null`` when it was not read. */
  readonly queue: QueueListing | null;
  readonly budget: number | null;
}

/** The subtask ids in plan order: as planned, then any the ledger names that the log did not. */
function planOrder(lines: readonly LedgerLine[], events: readonly RunEvent[]): readonly string[] {
  const order: string[] = [];
  for (const e of events)
    if (e.kind === "subtask_planned" && !order.includes(e.subtask)) order.push(e.subtask);
  for (const line of lines) if (!order.includes(line.id)) order.push(line.id);
  return order;
}

function rejectedAt(events: readonly RunEvent[], id: string, attempt: number): boolean {
  return events.some(
    (e) => e.kind === "attempt_rejected" && e.subtask === id && e.attempt === attempt,
  );
}

type Reopened = Extract<RunEvent, { kind: "subtask_reopened" }>;
type EndedUnmerged = Extract<RunEvent, { kind: "follow_up_ended" | "sign_off_fix_ended" }>;

/** The merge a task was put back to work after, as its lines and the log give it. */
interface Standing {
  /** The try that merged. */
  readonly accepted: number;
  /** The last ledger line that held the merge, whose results are the accepted try's. */
  readonly line: LedgerLine;
}

function standingOf(
  id: string,
  history: readonly HistoryLine[],
  events: readonly RunEvent[],
): Standing | null {
  const line = history.findLast((h) => h.line.id === id && h.line.mergeCommit !== null)?.line;
  if (line === undefined) return null;
  const merge = events.findLast(
    (e) => e.kind === "merged" && e.subtask === id && e.mergeCommit === line.mergeCommit,
  );
  return { accepted: merge?.kind === "merged" ? merge.attempt : line.attempts, line };
}

/** The try that ended without a merge after the task's last merge, where one did. */
function refusedAfterMerge(id: string, events: readonly RunEvent[]): EndedUnmerged | null {
  const last = events.findLast(
    (e) =>
      (e.kind === "merged" || e.kind === "follow_up_ended" || e.kind === "sign_off_fix_ended") &&
      e.subtask === id,
  );
  return last?.kind === "follow_up_ended" || last?.kind === "sign_off_fix_ended" ? last : null;
}

function reopeningOf(line: LedgerLine): Reopening {
  if (line.reopenedBy == null) return "unsaid";
  return line.reopenedBy === "follow_up" ? "follow-up" : "decision";
}

/**
 * The try the usage limit stopped the run on: the one named by the line before the halt, which is
 * its session's end or its review's. ``null`` where the run waits for no limit.
 */
export function stoppedByLimit(
  events: readonly RunEvent[],
  status: RunStatus | null,
): { readonly subtask: string; readonly attempt: number } | null {
  if (status === null || phaseOf(status) !== "waiting-limit") return null;
  const halt = events.findLastIndex((e) => e.kind === "halted" && e.reason === "usage_limit");
  const last = events
    .slice(0, Math.max(halt, 0))
    .findLast((e) => e.kind === "session_ended" || e.kind === "review_unavailable");
  return last === undefined ? null : attemptOf(last);
}

function stateOf(
  id: string,
  latest: LedgerLine,
  standing: Standing | null,
  { events, status, queue }: FoldContext,
): SubtaskState {
  if (latest.mergeCommit !== null) {
    const refused = refusedAfterMerge(id, events);
    return {
      kind: "merged",
      commit: latest.mergeCommit,
      ...(refused === null || standing === null
        ? {}
        : { stands: { accepted: standing.accepted, refused: refused.attempt } }),
    };
  }
  if (status?.waiting.includes(id) === true) return { kind: "closing-pass" };
  const limit = stoppedByLimit(events, status);
  if (limit?.subtask === id) return { kind: "waiting-limit", attempt: limit.attempt };
  const k = latest.attempts;
  const current = status !== null && status.halted === null && status.subtask === id;
  const working = current && status.kind === "attempt";
  const reopened = events.findLast(
    (e): e is Reopened => e.kind === "subtask_reopened" && e.subtask === id,
  );
  const escalation = events.findLast((e) => e.kind === "escalated" && e.subtask === id);
  let ordered: { readonly attempt: number; readonly by: string } | null = null;
  // A reopen after the escalation is a later matter: the escalation no longer says where it stands.
  if (escalation?.kind === "escalated" && escalation.seq > (reopened?.seq ?? -1)) {
    const itemId = escalation.itemId;
    if (queue?.open.some((item) => item.itemId === itemId) === true)
      return { kind: "waiting", itemId };
    const decided = queue?.decided.findLast((d) => d.itemId === itemId);
    // The run's own step comes before the decision that ordered it: a try that runs is running.
    if (!working) {
      if (decided !== undefined)
        return { kind: "decided", itemId, decision: decided.decision, by: decided.resolvedBy };
      return { kind: "sent", itemId };
    }
    const taken = events.findLast((e) => e.kind === "decision_taken" && e.itemId === itemId);
    if (taken?.kind === "decision_taken" && taken.verb === "reject") {
      const before = events.flatMap((e) => {
        const at = e.seq < escalation.seq ? attemptOf(e) : null;
        return at?.subtask === id ? [at.attempt] : [];
      });
      const last = before.length === 0 ? k : Math.max(...before);
      ordered = { attempt: Math.max(k, last + 1), by: taken.resolvedBy };
    }
  }
  const next = standing === null || reopened === undefined ? k : Math.max(k, reopened.attempt);
  if (current && phaseOf(status) === "stopped")
    return { kind: "stopped", attempt: Math.max(next, 1), since: status.lastLineAt ?? null };
  if (ordered !== null)
    return { kind: "in-progress", attempt: ordered.attempt, orderedBy: ordered.by };
  if (working) {
    if (k > 0 && rejectedAt(events, id, k))
      return { kind: "repairing", rejected: k, attempt: k + 1 };
    if (k > 1 && rejectedAt(events, id, k - 1))
      return { kind: "repairing", rejected: k - 1, attempt: k };
    return { kind: "in-progress", attempt: Math.max(next, 1) };
  }
  if (standing !== null) {
    const begun = k >= (reopened?.attempt ?? standing.line.attempts + 1);
    return {
      kind: "reopened",
      accepted: standing.accepted,
      tried: begun ? k : null,
      why: reopeningOf(latest),
    };
  }
  if (k > 0 && rejectedAt(events, id, k)) return { kind: "rejected", attempt: k };
  if (current) return { kind: "in-progress", attempt: Math.max(k, 1) };
  if (k === 0) return { kind: "not-started" };
  return { kind: "attempted", attempt: k };
}

/** Whether the run is still on the latest attempt, so a stage it lacks may yet record. */
function onLatestAttempt(state: SubtaskState, attempts: number): boolean {
  return (
    (state.kind === "in-progress" ||
      state.kind === "repairing" ||
      state.kind === "waiting-limit") &&
    state.attempt === attempts
  );
}

function stageOf(
  recorded: Verdict | "skipped" | "blocked" | null,
  attempts: number,
  open: boolean,
  noVerdict: string | null,
): StageResult {
  if (attempts === 0) return { kind: "no-attempt" };
  if (recorded !== null) return { kind: "recorded", result: recorded };
  if (noVerdict !== null) return { kind: "no-verdict", cause: noVerdict };
  return open ? { kind: "not-yet" } : { kind: "not-run" };
}

/** A task's id and those of every task that took its place, the latest last. */
function roundsOf(id: string, next: ReadonlyMap<string, string>): readonly string[] {
  const rounds = [id];
  for (let to = next.get(id); to !== undefined && !rounds.includes(to); to = next.get(to))
    rounds.push(to);
  return rounds;
}

/** Who ordered each try past the budget, as far as the log says it. */
function pastBudget(
  id: string,
  attempts: number,
  budget: number | null,
  events: readonly RunEvent[],
): string | null {
  if (budget === null || attempts <= budget) return null;
  const said: string[] = [];
  let unsaid = 0;
  const begun = (n: number): number =>
    events.find((e) => {
      const at = attemptOf(e);
      return at?.subtask === id && at.attempt === n;
    })?.seq ?? Infinity;
  for (let n = budget + 1; n <= attempts; n += 1) {
    const reopened = events.findLast(
      (e) => e.kind === "subtask_reopened" && e.subtask === id && e.attempt === n,
    );
    if (reopened?.kind === "subtask_reopened") {
      const by = decidedBy(events, reopened.itemId);
      said.push(
        reopened.itemId === null
          ? "a follow-up after sizing's change"
          : by === null
            ? "one more a queue decision ordered"
            : `one more ${by === "rule" ? "a fixed rule" : "a person"} ordered`,
      );
      continue;
    }
    // The decision that ordered a try stands between the try before it and its own first line.
    const fix = events.findLast(
      (e) =>
        e.kind === "decision_taken" &&
        e.subtask === id &&
        e.verb === "reject" &&
        e.acts &&
        e.seq < begun(n) &&
        e.seq > begun(n - 1),
    );
    if (fix?.kind === "decision_taken")
      said.push(
        `the one fix ${fix.resolvedBy === RULES_SIGN_AS ? "a fixed rule" : "a person"} ordered`,
      );
    else unsaid += 1;
  }
  if (unsaid > 0) said.push(`${String(unsaid)} more`);
  return said.join(", then ");
}

/** The refused try's results: the follow-up's own fields, or the last line that try wrote. */
function refusedTry(
  id: string,
  latest: LedgerLine,
  history: readonly HistoryLine[],
  events: readonly RunEvent[],
): RefusedTry | null {
  if (latest.mergeCommit === null) return null;
  const ended = refusedAfterMerge(id, events);
  const of = (
    attempt: number | null,
    line: { gate: LedgerLine["gate"]; review: LedgerLine["review"] },
  ) => ({
    attempt,
    gate: stageOf(line.gate, attempt ?? 1, false, null),
    review: stageOf(line.review, attempt ?? 1, false, null),
  });
  const own = { gate: latest.followUpGate ?? null, review: latest.followUpReview ?? null };
  if (ended?.kind === "follow_up_ended") return of(ended.attempt, own);
  if (ended !== null) {
    const line = history.findLast(
      (h) => h.line.id === id && h.line.attempts === ended.attempt && h.line.mergeCommit === null,
    )?.line;
    return of(ended.attempt, line ?? { gate: null, review: null });
  }
  // With no log read, the line's own fields still say that a follow-up was refused.
  return events.length === 0 && (own.gate !== null || own.review !== null) ? of(null, own) : null;
}

/** The ledger as one row per task, in plan order, each with its whole history. */
export function foldLedger(
  lines: readonly LedgerLine[],
  context: FoldContext,
): readonly SubtaskRow[] {
  const next = successors(context.events);
  const taken = new Set(next.values());
  const order = planOrder(lines, context.events).filter((id) => !taken.has(id));
  const rows = order.flatMap((first) => {
    const rounds = roundsOf(first, next);
    const id = rounds.at(-1) ?? first;
    const history = lines.flatMap((line, i) =>
      rounds.includes(line.id) ? [{ position: i + 1, line }] : [],
    );
    const written = history.at(-1)?.line;
    if (written === undefined) return [];
    // A task just started again may have no line of its own yet: nothing of it has run.
    const latest: LedgerLine = history.findLast((h) => h.line.id === id)?.line ?? {
      id,
      role: written.role,
      attempts: 0,
      gate: null,
      review: null,
      mergeCommit: null,
    };
    return [{ id, latest, history, restarts: rounds.length - 1 }];
  });
  return rows.map(({ id, latest, history, restarts }, i) => {
    const standing = standingOf(id, history, context.events);
    const state = stateOf(id, latest, standing, context);
    const k = latest.attempts;
    const refused = refusedTry(id, latest, history, context.events);
    // Until the try it was reopened for begins, the results on record are the accepted try's.
    const waits =
      standing !== null &&
      ((state.kind === "reopened" && state.tried === null) ||
        (state.kind === "in-progress" && state.attempt > k));
    const shown = waits ? standing.line : latest;
    const open = onLatestAttempt(state, k);
    const unavailable =
      state.kind === "waiting-limit"
        ? undefined
        : context.events.findLast(
            (e) => e.kind === "review_unavailable" && e.subtask === id && e.attempt === k,
          );
    return {
      id,
      role: latest.role,
      position: i + 1,
      of: rows.length,
      state,
      attempts: k,
      budget: context.budget,
      gate: stageOf(shown.gate, k, open, null),
      review: stageOf(
        shown.review,
        k,
        open,
        unavailable?.kind === "review_unavailable" ? unavailable.cause : null,
      ),
      resultsOf:
        standing !== null && (waits || refused?.attempt != null) ? standing.accepted : null,
      refused,
      past: pastBudget(id, k, context.budget, context.events),
      restarts,
      mergeCommit: latest.mergeCommit,
      history,
    };
  });
}

function capital(text: string): string {
  return `${(text[0] ?? "").toUpperCase()}${text.slice(1)}`;
}

/** A subtask's name as a person reads it: the module its role builds, from the plan. */
export function subtaskLabel(row: Pick<SubtaskRow, "role">): string {
  return `${capital(row.role.replaceAll("_", " "))} module`;
}

/**
 * "2 of 3" where the server sent the budget, otherwise the count alone. A try past the budget is
 * named by who ordered it, as the log says it: a follow-up of the harness, or a decision's fix.
 */
export function attemptsWords(row: Pick<SubtaskRow, "attempts" | "budget" | "past">): string {
  if (row.budget === null) return String(row.attempts);
  if (row.past !== null) return `${String(row.budget)} of ${String(row.budget)}, then ${row.past}`;
  return `${String(row.attempts)} of ${String(row.budget)}`;
}

const DECISION_WORDS: Readonly<Record<string, string>> = {
  approve: "approved",
  reject: "rejected",
  "choose sizing": "chose sizing's value",
  "choose domain": "chose the domain's value",
  "choose producer": "chose the producer's work",
  "choose consumer": "chose the consumer's work",
};

/** Why a merged task is to be done again, as the end of a sentence. */
const REOPENED_WORDS: Readonly<Record<Reopening, string>> = {
  "follow-up": "since sizing changed a value it uses",
  decision: "as a queue decision ordered",
  unsaid: "",
};

function reopenedWords(state: Extract<SubtaskState, { kind: "reopened" }>): string {
  const why = REOPENED_WORDS[state.why];
  const accepted = `Accepted at try ${String(state.accepted)}`;
  if (state.tried === null) return `${accepted}; to be done again${why === "" ? "" : `, ${why}`}`;
  const ordered = why === "" ? " " : `, ordered ${why}, `;
  return `${accepted}; try ${String(state.tried)}${ordered}has not been accepted`;
}

/** Who signed a decision: a fixed rule by what it is, a person by the name written. */
function signedBy(name: string): string {
  return name === RULES_SIGN_AS ? "a fixed rule of the run" : name;
}

/** What was decided. A fixed rule's note is its own name in the record, so only its act is told. */
function decisionWords(decision: string, by: string): string {
  const act = by === RULES_SIGN_AS ? (decision.split(":")[0] ?? decision) : decision;
  return DECISION_WORDS[act] ?? act;
}

/** Where a subtask stands, as a sentence no stronger than the record it is read from. */
export function stateWords(state: SubtaskState): string {
  switch (state.kind) {
    case "merged":
      return state.stands === undefined
        ? "Accepted into the design"
        : `Accepted into the design at try ${String(state.stands.accepted)}, which stands: ` +
            `try ${String(state.stands.refused)} was not accepted`;
    case "reopened":
      return reopenedWords(state);
    case "waiting-limit":
      return `Try ${String(state.attempt)} waits for the usage limit to reset`;
    case "closing-pass":
      return "Waiting: sizing's closing pass is ordered to write the value a person chose.";
    case "waiting":
      return "Escalated: waiting for a person's decision";
    case "decided":
      return `Decided by ${signedBy(state.by)}: ${decisionWords(state.decision, state.by)}. Not accepted.`;
    case "sent":
      return "Escalated: sent to a person to decide";
    case "repairing":
      return `Rejected at try ${String(state.rejected)}; repairing in try ${String(state.attempt)}`;
    case "in-progress":
      return (
        `In progress: try ${String(state.attempt)}` +
        (state.orderedBy === undefined ? "" : `, ordered by ${signedBy(state.orderedBy)}`)
      );
    // Worded as a test outside this screen holds it: "attempt", not "try", here alone.
    case "stopped":
      return state.since === null
        ? `No activity at attempt ${String(state.attempt)}; the run appears to have stopped`
        : `No activity at attempt ${String(state.attempt)} since ${dayAndMinute(state.since)}; the run appears to have stopped`;
    case "rejected":
      return `Rejected at try ${String(state.attempt)}. Not accepted.`;
    case "not-started":
      return "Not started";
    case "attempted":
      return `Not accepted after try ${String(state.attempt)}`;
  }
}
