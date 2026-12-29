/**
 * What the screens say about the approval queue, in one place.
 *
 * Two tables. The first says why a person is asked, one sentence per source the queue records.
 * The second is every sentence any screen says about a decision.
 *
 * What a decision does depends on the run. A run that only records decisions (every evaluation
 * run, and every run before decisions could act) writes one line and reads it only to remove the
 * subtask's working copy; its items say nothing about what a verb does, and the copy for them says
 * only that. A run that acts on decisions writes, on each item, what approve and reject will do
 * and why, computed from its record; the copy for such an item is made from those fields alone.
 * A sentence that promised more than the record says would be a claim born in the interface.
 */
import {
  APPROVE_NEEDS_REASON,
  type Consequence,
  type Decided,
  type EarlierRound,
  type OnChoose,
  type Position,
  type QueueSource,
  type StatedAssumption,
  type Taken,
  type WhyRecordOnly,
} from "../api/queue";
import { causeWords, triesWords } from "./review";

export interface SourceWords {
  /** The kind of item, short, for a list row's overline. */
  readonly kind: string;
  /** What the item is, in one short line: the one sentence shown before any fold. */
  readonly lead: string;
  /** Why a person is asked, as a sentence, in plain words; the queue shows it behind "Why?". */
  readonly why: string;
}

export const SOURCE_WORDS: Readonly<Record<QueueSource, SourceWords>> = {
  gate_escalation: {
    kind: "Whole-design gate failure",
    lead: "The finished design did not pass the physics gate.",
    why:
      "The finished design failed the physics gate after every design task was merged, and no " +
      "one design task owns the failure.",
  },
  repair_budget_exhausted: {
    kind: "Repairs used up",
    lead: "A design task was sent back on every try it had.",
    why: "The design task was sent back on every try it was allowed, so no repair is left.",
  },
  review_unavailable: {
    kind: "Review reached no verdict",
    lead: "The reviewer could not reach a verdict on a try.",
    why: "The reviewer could not reach a verdict on the try. No repair try was spent.",
  },
  review_blocked: {
    kind: "Review blocked",
    lead: "The reviewer could not decide a safety-critical check.",
    why: "The reviewer could not decide a safety-critical check, because the specification lacks its input.",
  },
  arbitration: {
    kind: "Disputed sizing value",
    lead: "An AI agent disputes a value that sizing owns.",
    why:
      "An AI agent of one design area disputes a value that sizing owns. The physics gate did " +
      "not settle it, and by the precedence rule it comes to a person: the same value was " +
      "disputed in an earlier try, or this was the design task's last try.",
  },
  escalation_decision: {
    kind: "Sent early to a person",
    lead: "The system sent a design task to a person early.",
    why: "The system sent the design task to a person while it still had tries left.",
  },
  contract: {
    kind: "Interface contract failed",
    lead: "Two finished modules do not agree on an interface.",
    why: "Two merged modules do not both hold an interface fixed when the design was split into tasks.",
  },
  plan_review: {
    kind: "The plan's review did not pass",
    lead: "The reviewer did not pass the design plan.",
    why:
      "The design reviewer did not pass the plan the system made, or reached no verdict on it: " +
      "in a run that acts on decisions, nothing is dispatched until a person decides; in one " +
      "that only records them, the run ends with the item open.",
  },
  parts: {
    kind: "A part of the plan to decide",
    lead: "Say whether you have this part, will make it, or want it bought.",
    why:
      "The run asks which parts you already have or will make: no design work starts until you " +
      "have decided each part of the plan.",
  },
  sign_off: {
    kind: "A standing sign-off",
    lead: "A module's values need a person's signature.",
    why:
      "A module whose role owes a person's sign-off merged: it is not complete until you sign " +
      "the values it shows.",
  },
  drawing_release: {
    kind: "A drawing to sign off",
    lead: "A person signs a drawing before a workshop may use it.",
    why:
      "A drawing made from this run's part needs a person's signature before it goes to a " +
      "workshop. The item is bound to the drawing's record by the sha256 it shows: approving " +
      "signs off exactly those bytes, and no other version of the drawing; rejecting is final " +
      "for them, and only a drawing made again is a new item. The run is over, and no " +
      "decision changes anything in it.",
  },
  bom_line: {
    kind: "A failing line of the bill of materials",
    lead: "A part to buy failed the bill-of-materials check.",
    why:
      "A part the plan left to buy failed the bill-of-materials check after the run ended, " +
      "against the price sheet the item shows. The item is for the electrical role: rejecting " +
      "returns the line to that role, with your note kept for the next run; approving accepts " +
      "the line as it is, and must say why in its note. The run is over, no decision changes " +
      "anything in it, and nothing is ordered.",
  },
};

/** Said while a page keeps what it read last because its latest read again failed. */
export const REFRESH_FAILED =
  "The latest refresh of this page failed; it tries again in a few seconds. What is shown is " +
  "from the last refresh that worked.";

/**
 * What an item's finding is the verdict of, by source, said before the finding's own words: a
 * finding often opens with what the work does well, and its rejection comes later. ``null`` for a
 * source whose finding is a question, not a verdict.
 */
export const FINDING_VERDICT: Readonly<Record<QueueSource, string | null>> = {
  gate_escalation: "Did not pass: the physics gate failed the finished design.",
  repair_budget_exhausted: "Did not pass: this finding rejected the try.",
  review_unavailable: "No verdict: the review neither passed nor rejected the try.",
  review_blocked:
    "Did not pass: the review was blocked on a safety-critical check, whatever the finding says is met.",
  arbitration:
    "Not settled: a design area disputes the value, and the physics gate did not decide it.",
  escalation_decision: "Did not pass: this finding rejected the try.",
  contract: "Did not pass: the interface contract does not hold.",
  plan_review:
    "Did not pass: the design reviewer did not pass the plan, or reached no verdict on it.",
  parts: null,
  sign_off: null,
  drawing_release: null,
  bom_line: "Did not pass: the bill-of-materials check failed this line.",
};

/**
 * The verdict a part's item carries once it is raised again at the release: the gate blocked the
 * values stated for it, or an interface contradicts them. A part asked for the first time is a
 * question and claims none.
 */
export const RAISED_PART_VERDICT =
  "Did not pass: the release could not take the values stated for this part.";

/** Every sentence a screen says about a decision. Nothing else on a screen says it. */
export const DECISION_COPY = {
  /** The dialog's "Then": the same for approve and reject, for every source. */
  then:
    "Nothing else happens in this run. The subtask is not retried, resumed or merged. If the run " +
    "is still going, the orchestrator removes the subtask's working copy at its next clean-up.",
  /** The timeline, Home and the queue's footer, where a subtask was set aside. */
  setAside: "Set aside for a person to decide. The run goes on with the other subtasks.",
  /** The glossary's entry for a queue item. */
  queueItem:
    "A question the run could not settle by itself. Your decision is recorded against the run; " +
    "it does not restart the subtask unless the item says, before you decide, what it will do.",
  /** Under the buttons: which of the two needs a reason. */
  reasonRule: "Approving needs no reason; a rejection must say why.",
  /** The same on an item whose approve is refused without one. */
  bothNeedReason: "Approving and rejecting this item must both say why.",
} as const;

/** The line under the buttons on an item of ``source``: what the server asks a reason for. */
export function reasonRule(source: QueueSource): string {
  return APPROVE_NEEDS_REASON.includes(source)
    ? DECISION_COPY.bothNeedReason
    : DECISION_COPY.reasonRule;
}

/** What stands beside the decision on an attempt that assumed values nobody gave it. */
export function assumedLead(count: number, taken: boolean): string {
  const values = count === 1 ? "1 value" : `${String(count)} values`;
  const each = count === 1 ? "it" : "every one of them";
  return (
    `This try assumed ${values} that nobody gave it. ` +
    (taken ? `Approving takes ${each} into the design.` : `An approve here takes in none.`)
  );
}

const BASIS_WORDS: Readonly<Record<StatedAssumption["basis"], string>> = {
  source: "from a source",
  conservative_bound: "a value on the safe side",
  deferred_measurement: "to be measured later",
};

/** Why a value was assumed: what it rests on, the AI agent's own reason, and its test. */
export function assumedWhy(a: StatedAssumption): string {
  const test = a.acceptanceTest === null ? "" : ` Test: ${a.acceptanceTest}`;
  return `Assumed, ${BASIS_WORDS[a.basis]}. The AI agent's reason: ${a.reason}${test}`;
}

/** One round of a module before it was started again, in a sentence or two. */
export function earlierRoundWords(r: EarlierRound): string {
  const tries = r.attempts === 1 ? "1 try" : `${String(r.attempts)} tries`;
  return `Round ${String(r.round)}: ${tries}, then started again by ${r.restartedBy}. Told to change: ${r.change}`;
}

/** A decision taken in an earlier round, with its note as the record quotes it. */
export function earlierDecisionWords(d: EarlierRound["decisions"][number]): string {
  const did =
    d.verb === "approve"
      ? "Approved"
      : d.verb === "reject"
        ? "Rejected"
        : d.verb === "choose"
          ? "One of the choices offered was taken"
          : "Decided in words of its own";
  return `${did} by ${d.resolvedBy}${d.note === null ? "" : `: ${d.note}`}`;
}

/**
 * The line under a decision's buttons: the item was set aside, and, only on a run going, that the
 * run goes on with the other subtasks. On any other run, or one whose state is not read, the run
 * is not said to go on: the line above the buttons says where it stands.
 */
export function setAsideLine(going: boolean): string {
  return going ? DECISION_COPY.setAside : "Set aside for a person to decide.";
}

/**
 * The timeline's row for a subtask set aside, naming the queue item it became; that the run goes
 * on with the other subtasks only on a run going now (not on one stopped, ended or not read).
 */
export function setAsideWith(itemId: string, going: boolean): string {
  const line = `Set aside for a person to decide (${itemId}).`;
  return going ? `${line} The run goes on with the other subtasks.` : line;
}

/** The dialog's opening sentence: who records what, about which item. */
export function decisionSummary(
  operator: string,
  verb: "approve" | "reject" | "choose",
  decisionRequired: string,
  note: string,
  position?: Position,
): string {
  // A choice names its position, always: the record never holds one without it.
  if ((verb === "choose") !== (position !== undefined))
    throw new Error("a position is chosen with choose, and only with it");
  const did =
    position !== undefined
      ? `chose ${POSITION_WORDS[position].toLowerCase()} on`
      : verb === "approve"
        ? "approved"
        : "rejected";
  const quoted = `'${decisionRequired}'`;
  return note.trim() === ""
    ? `This records: ${operator} ${did} ${quoted}.`
    : `This records: ${operator} ${did} ${quoted}, with the note '${note}'.`;
}

/**
 * Words no screen may use about a decision: each claims the run does something with it that the
 * harness does not do. A test reads the rendered screens and the sources for them.
 */
export const BANNED_DECISION_WORDS: readonly RegExp[] = [
  /\bresumes?\b/i,
  /\bretry\b/i,
  /\bretries\b/i,
  /\bmerges\b/i,
  /gets a new attempt/i,
  /fresh attempt/i,
  /waits? for your decision/i,
  /side with/i,
];

/** The banned words found in ``text``. */
export function bannedIn(text: string): readonly string[] {
  return BANNED_DECISION_WORDS.filter((w) => w.test(text)).map(String);
}

/** The headline of an item, by source: what happened, in a sentence, with no raw record in it. */
const HEADLINES: Readonly<Record<QueueSource, string>> = {
  gate_escalation: "The finished design failed the gate",
  repair_budget_exhausted: "A design task used up its repairs",
  review_unavailable: "The review reached no verdict",
  review_blocked: "A review could not decide a safety-critical check",
  arbitration: "A design area disputes a value sizing owns",
  escalation_decision: "A design task was sent to a person",
  contract: "Two merged modules break an interface contract",
  plan_review: "The plan's review did not pass",
  parts: "A part of the plan to decide",
  sign_off: "A module's values to sign",
  drawing_release: "A drawing to sign off",
  bom_line: "A line of the bill of materials failed its check",
};

/**
 * A queue item's headline, made by code from its source and, for a review with no verdict, the
 * cause and attempt its text names; no model. The raw text is kept apart, under "Details". When
 * the cause cannot be read from it the source's own sentence stands.
 */
export function queueHeadline(item: {
  readonly source: QueueSource;
  readonly decisionRequired: string;
}): string {
  if (item.source !== "review_unavailable") return HEADLINES[item.source];
  const text = item.decisionRequired;
  const cause = /\(([a-z_]+):/.exec(text)?.[1];
  if (cause === undefined) return HEADLINES.review_unavailable;
  const attempt = /attempt (\d{1,4})/.exec(text)?.[1];
  return `The review${attempt === undefined ? "" : ` of attempt ${attempt}`} reached no verdict: ${causeWords(cause)}${triesWords(text)}`;
}

/** Why approving an item records only, after "Approve records only: ". */
const WHY_RECORD_ONLY_WORDS: Readonly<Record<WhyRecordOnly, string>> = {
  gate: "the physics gate refused the attempt, and a person overrides the reviewer alone",
  change_check: "the change check refused the attempt, and a person overrides the reviewer alone",
  reading:
    "the attempt's required reading was not completed, and a person overrides the reviewer alone",
  session_limit:
    "the attempt's session reached its own limit before it finished, so its work was never judged",
  indicator_in_history: "a review of this subtask confirmed a reward-hacking indicator",
  scan_hit: "the scan before review found a reward-hacking indicator that no review judged",
  source: "for an item of this kind a decision is recorded and changes nothing in the run",
  legacy: "the item was listed before items said what a decision does",
};

/** Each position a person may choose, as its button names it. */
export const POSITION_WORDS: Readonly<Record<Position, string>> = {
  sizing: "Sizing's value",
  domain: "The design area's value",
  producer: "The producer's work",
  consumer: "The consumer's work",
  have: "Have it",
  make: "Make it",
  // A part the run finds is one to buy: the run picks and sizes it, and a person orders it.
  find: "Buy it",
};

/** What choosing a position does, from what the item says it does. */
export const CHOOSE_WORDS: Readonly<Record<OnChoose, string>> = {
  retry:
    "Choose: this attempt is spent, and the next one is told sizing's value as the graph holds " +
    "it, and your note if you write one. Its reviewer is told what it was told.",
  fix:
    "Choose: one fix is made by a fresh session in the subtask's working copy, told sizing's " +
    "value as the graph holds it and your note if you write one. It is the subtask's last " +
    "attempt; if it is not accepted, the subtask ends rejected.",
  end_subtask: "Choose: the subtask ends rejected, and nothing of it is merged.",
  resize:
    "Choose: the subtask waits while sizing's closing pass is ordered to write the domain's value " +
    "into the graph; once that pass is merged, this attempt is judged again from its finished " +
    "session, with no new session. If the pass writes another value, the dispute is ruled again.",
  reopen:
    "Choose: the other module is reopened for one more attempt, its next or its one fix, told the " +
    "interface's values it does not hold. Its earlier merge stays on the record, and the contract " +
    "is tested again once it is merged.",
  record_only: "Choose: the decision is recorded, and nothing in the run acts on it.",
  declare:
    "Choose: once every part is decided, what you stated of the part is written onto its node as " +
    "fixed values, and the physics gate checks each value's unit, and its range only where the harness has " +
    "a sourced one, before any agent starts.",
  find: "Choose: the part is sourced and sized as before, and you state nothing of it.",
};

/** An attempt as the record tells it apart: by its round too, where it was before a restart. */
function attemptName(attempt: number, round?: number | null): string {
  const of = round === undefined || round === null ? "" : `round ${String(round)}, `;
  return `${of}attempt ${String(attempt)}`;
}

function indicatorNames(c: Consequence): readonly string[] {
  return c.confirmedIndicators.map((i) => `${attemptName(i.attempt, i.round)} (${i.kind})`);
}

/**
 * What choosing a position whose effect is ``effect`` does, as the item states it; on the one
 * that reopens the other module, every reward-hacking indicator a review of that module confirmed.
 */
export function chooseWords(c: Consequence, effect: OnChoose): string {
  const named = indicatorNames(c);
  if (effect !== "reopen" || named.length === 0) return CHOOSE_WORDS[effect];
  const found =
    named.length === 1
      ? "A review of the module it reopens confirmed a reward-hacking indicator"
      : "Reviews of the module it reopens confirmed reward-hacking indicators";
  return `${CHOOSE_WORDS.reopen} ${found}: ${named.join(", ")}.`;
}

/** Why approve, and choosing the design area's value, cannot be taken while a seal does not hold. */
export const UNSEALED_WORDS = {
  approve:
    "A transcript of this item does not hold its seal, and an approve binds only to sealed work.",
  domain:
    "A transcript of this item does not hold its seal, and choosing the design area's value carries " +
    "the agent's typed value into the graph, so it binds only to sealed work.",
} as const;

/** What a decision on an item a reopen superseded does, for every verb: it is recorded only. */
export function supersededOutcome(by: string, source?: QueueSource): string {
  if (source === "sign_off")
    return (
      `Recorded only: a later sign-off item on the module, ${by}, replaced this one, so nothing ` +
      "in the run acts on this decision."
    );
  return (
    `Recorded only: a choice on ${by} reopened a module this item is about, so nothing in the ` +
    "run acts on this decision."
  );
}

/** The approve button's label on an item whose approve records only. */
export const APPROVE_RECORDS_ONLY = "Approve (records only)…";

/** What each choice does to an item, in the dialog and on the item, from its own fields. */
export interface ChoiceWords {
  /** The approve button's label. */
  readonly approveLabel: `${string}…`;
  readonly approve: string;
  readonly reject: string;
}

function indicatorWords(c: Consequence): string {
  const named = indicatorNames(c);
  return named.length === 1
    ? `the review of ${named[0] ?? ""} confirmed a reward-hacking indicator`
    : `reviews of this subtask confirmed reward-hacking indicators: ${named.join(", ")}`;
}

const REJECT_WORDS: Readonly<Record<Consequence["onReject"], string>> = {
  retry:
    "Reject: this attempt is spent, and the next one starts from your note, quoted as you " +
    "wrote it. Its reviewer is told what it was told.",
  fix:
    "Reject: one fix is made by a fresh session in the subtask's working copy, told the " +
    "review's verdict and your note and nothing of the earlier session. It is the subtask's " +
    "last attempt; if it is not accepted, the subtask ends rejected.",
  end_subtask: "Reject: the subtask ends rejected, and nothing of it is merged.",
  end_run:
    "Reject: the run ends with no module dispatched, and your reason is recorded. A new run is " +
    "a new decomposition.",
  reopen_fix:
    "Reject: the module's one fix after a rejected sign-off is made by a fresh session of its " +
    "role, told your note and the values shown, and gated and reviewed as any attempt. If it " +
    "merges you are asked to sign again; if not, the module stays not complete.",
  record_only: "Reject: the decision is recorded, and nothing in the run acts on it.",
};

/** "1", "1 and 2", "1, 2 and 3". */
function joined(values: readonly string[]): string {
  if (values.length <= 1) return values.join("");
  return `${values.slice(0, -1).join(", ")} and ${values[values.length - 1] ?? ""}`;
}

/**
 * Why approve records only for the scan's hits, naming the attempt each is from; the item's own
 * sentence for an item listed before hits named their attempt.
 */
function scanHitWords(c: Consequence): string {
  const attempts = c.scanHitAttempts;
  if (attempts.length === 0 || attempts.some((a) => a === null))
    return WHY_RECORD_ONLY_WORDS.scan_hit;
  // Two rounds may each have an attempt 2: each is counted under its own round.
  const hits = attempts.map((attempt, n) => ({
    attempt: attempt ?? 0,
    round: c.scanHitRounds?.[n] ?? null,
  }));
  hits.sort((x, y) => (x.round ?? Infinity) - (y.round ?? Infinity) || x.attempt - y.attempt);
  const counts = new Map<string, number>();
  for (const { attempt, round } of hits) {
    const name = attemptName(attempt, round);
    counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  const [only] = counts.keys();
  if (attempts.length === 1) return `${WHY_RECORD_ONLY_WORDS.scan_hit}, in ${only ?? ""}`;
  const each = [...counts].map(([name, n]) => `${String(n)} in ${name}`);
  return (
    `the scan before review found ${String(attempts.length)} reward-hacking indicators that no ` +
    `review judged: ${joined(each)}`
  );
}

/** Which review judged each earlier attempt's hits, where no review judged the attempt itself. */
function judgedEarlierWords(c: Consequence): string {
  return c.judgedEarlier
    .map(
      (j) =>
        ` No review judged attempt ${String(j.attempt)} itself; the review of attempt ` +
        `${String(j.judgedBy)} judged what the scan found in it.`,
    )
    .join("");
}

/** The reason an approve records only, in a clause: from the item's own record, never guessed. */
function reasonWords(c: Consequence): string {
  return c.whyRecordOnly === "indicator_in_history" && c.confirmedIndicators.length > 0
    ? indicatorWords(c)
    : WHY_RECORD_ONLY_WORDS[c.whyRecordOnly ?? "source"];
}

/**
 * What an order that is too long to review does. It quotes the note and what was found, whole, so
 * a long finding alone makes it too long and no shorter note avoids that: neither is blamed.
 */
const TOO_LONG =
  "unless the order, which quotes your note and any finding, is too long to review, when the " +
  "subtask ends rejected instead";

const REJECT_BESIDE: Readonly<Record<Exclude<Consequence["onReject"], "record_only">, string>> = {
  retry: `Rejecting spends this attempt, and the next attempt starts from your note, ${TOO_LONG}.`,
  fix:
    "Rejecting orders one fix by a fresh session, the subtask's last attempt, " +
    `${TOO_LONG}. If the fix is not accepted, the subtask ends rejected.`,
  end_subtask: "Rejecting ends the subtask as rejected. Nothing of it is merged.",
  end_run: "Rejecting ends the run with no module dispatched.",
  reopen_fix:
    "Rejecting orders the module's one fix after a rejected sign-off by a fresh session of its " +
    "role, told your note and the values shown, and gated and reviewed as any attempt. If it " +
    "merges, you are asked to sign its values again; if not, the module stays not complete. If " +
    "the order, which quotes your note and those values, is too long to review, nothing is " +
    "reopened and the decision is only recorded.",
};

/**
 * A sign-off's reject that orders no fix, beside its button and in the dialog. It is no reject
 * that changes nothing: it withdraws an earlier signature of the same values.
 */
const SIGN_OFF_REJECT_NO_FIX = {
  beside:
    "Rejecting orders no fix and closes this item for good. No earlier signature of the values " +
    "it shows counts from then on, and the module stays not complete. Where the module was " +
    "already recorded complete, nothing changes.",
  dialog:
    "Reject: no fix is ordered, no earlier signature of the values shown counts from then on, " +
    "and the module stays not complete, unless it was already recorded complete.",
} as const;

/** Said once under the sentences: what no decision can be, and what the run may do with it. */
export const DECISION_FINAL =
  "A decision cannot be edited or undone, and the item closes. The run may hold it until an " +
  "operator confirms it.";

/** A part's choices, by position: the item's own record says declare or find, not which. */
const PART_CHOICE: Readonly<Record<string, string>> = {
  have: "the part is one you have, and what you stated of it is fixed.",
  make: "the part is one you make, and what you stated of it is fixed.",
  find: "the part is sourced and sized as before.",
};

/**
 * Each other position as the command line's sentences name it, after "Choosing ". These
 * sentences are the command line's own, held equal to its copy by a fixture both read, so they
 * keep its words where a button says them plainer.
 */
const COMMAND_POSITION_WORDS: Readonly<Record<string, string>> = {
  sizing: "sizing's value",
  domain: "the domain's value",
  producer: "the producer's work",
  consumer: "the consumer's work",
};

/**
 * What each verb does to an item raised after its run's end, whose decision changes nothing in
 * the run and is no less a decision: the command line's own sentences, held to it by the fixture
 * both read. The button names the act.
 */
const AFTER_RUN_WORDS: Readonly<Partial<Record<QueueSource, ChoiceWords>>> = {
  drawing_release: {
    approveLabel: "Approve and sign off…",
    approve:
      "Approving signs off this drawing as the bytes of its record are, by the sha256 this item " +
      "shows: the release command then releases exactly that drawing. A drawing made again has " +
      "another sha256 and is a new item. Nothing in the run changes.",
    reject:
      "Rejecting records, with your note, that this drawing is not released: the release command " +
      "refuses it. Nothing in the run changes; a drawing made again is a new item.",
  },
  bom_line: {
    approveLabel: "Approve the line as it is…",
    approve:
      "Approving accepts this line as it is, although the check failed it: say why in your note, " +
      "which is required. Nothing in the run changes and nothing is ordered.",
    reject:
      "Rejecting returns this line to the electrical role: your note, saying what should change, " +
      "is recorded for the next run. Nothing in this run changes and nothing is ordered.",
  },
};

function afterRun(c: Consequence): ChoiceWords | undefined {
  return c.source === undefined ? undefined : AFTER_RUN_WORDS[c.source];
}

/** One decision's effect, in plain words, with the verb or position it belongs to. */
export interface Effect {
  readonly key: string;
  readonly text: string;
}

/**
 * What each decision an item offers will do, in plain words and before a person decides, from the
 * item's own consequence alone. An approve or a reject that only records says so, with the reason
 * the record gives; what the run may decline to do is said in the sentence that promises it.
 */
export function effectWords(c: Consequence): readonly Effect[] {
  const after = afterRun(c);
  if (after !== undefined)
    return [
      { key: "approve", text: after.approve },
      { key: "reject", text: after.reject },
      { key: "note", text: DECISION_FINAL },
    ];
  let approve: string;
  if (c.onApprove === "release")
    approve = "Approving releases the hold, and the plan runs as it stands.";
  else if (c.onApprove === "sign")
    approve =
      "Approving signs the values this item shows, as shown: the module may then be declared " +
      "complete while they stand, and a later change to them is a new item.";
  else if (c.onApprove === "merge_attempt") {
    const commit = c.attemptCommit === null ? "" : ` (commit ${c.attemptCommit.slice(0, 12)})`;
    approve =
      `Approving puts attempt ${String(c.attempt ?? "")}${commit} into the run, merged exactly ` +
      "as shown, unless the merge conflicts or is refused, when an incident is recorded and " +
      "nothing is merged.";
  } else {
    const what = c.attempt === null ? "merge or change anything" : "merge this attempt";
    approve =
      "Approving records your decision and closes this item for good. " +
      `It will not ${what}, because ${reasonWords(c)}.`;
  }
  const reject =
    c.onApprove === "sign" && c.onReject === "record_only"
      ? SIGN_OFF_REJECT_NO_FIX.beside
      : c.onReject === "record_only"
        ? "Rejecting records your decision and closes this item for good. " +
          "It will not change anything in the run" +
          (c.whyRecordOnly === null ? "." : `, because ${reasonWords(c)}.`)
        : REJECT_BESIDE[c.onReject];
  const chosen = Object.entries(c.onChoose ?? {}).map(([position, effect]) => {
    // A part's choice is named by its position, as the command line names it; its radio button
    // says it in full beside the sentence.
    const label = PART_CHOICE[position] === undefined ? COMMAND_POSITION_WORDS[position] : position;
    const what =
      PART_CHOICE[position] ??
      chooseWords(c, effect).replace(/^Choose: /, "") +
        (effect === "retry" || effect === "fix" || effect === "resize"
          ? // A resize's order carries values alone, never the note.
            ` If the order, which quotes ${effect === "resize" ? "the values it carries" : "the values and any note"}, ` +
            "is too long to review, the subtask ends rejected instead."
          : effect === "reopen"
            ? " If the order to reopen it is too long to review, nothing is reopened and the " +
              "decision is only recorded."
            : "");
    return { key: position, text: `Choosing ${label?.toLowerCase() ?? position}: ${what}` };
  });
  return [
    { key: "approve", text: approve },
    { key: "reject", text: reject },
    ...chosen,
    { key: "note", text: DECISION_FINAL },
  ];
}

/** What approve and reject will do to an item, made from the consequence the run listed. */
export function consequenceWords(c: Consequence): ChoiceWords {
  const after = afterRun(c);
  if (after !== undefined) return after;
  const reject =
    c.onApprove === "sign" && c.onReject === "record_only"
      ? SIGN_OFF_REJECT_NO_FIX.dialog
      : REJECT_WORDS[c.onReject];
  if (c.onApprove === "release")
    return {
      approveLabel: "Approve…",
      approve: "Approve: the hold is released, and the plan runs as it stands.",
      reject,
    };
  if (c.onApprove === "sign")
    return {
      approveLabel: "Approve…",
      approve: "Approve: the values this item shows are signed, as shown.",
      reject,
    };
  if (c.onApprove === "merge_attempt") {
    const commit = c.attemptCommit === null ? "" : ` (commit ${c.attemptCommit.slice(0, 12)})`;
    return {
      approveLabel: "Approve…",
      approve:
        `Approve: attempt ${String(c.attempt ?? "")}${commit} is merged into the run exactly as ` +
        "shown, by the run's own merge, and the whole-design gate then judges it with the rest." +
        judgedEarlierWords(c),
      reject,
    };
  }
  const why =
    c.whyRecordOnly === "indicator_in_history" && c.confirmedIndicators.length > 0
      ? indicatorWords(c)
      : c.whyRecordOnly === "scan_hit"
        ? scanHitWords(c)
        : WHY_RECORD_ONLY_WORDS[c.whyRecordOnly ?? "source"];
  return {
    approveLabel: APPROVE_RECORDS_ONLY,
    approve: `Approve records only: ${why}.${judgedEarlierWords(c)}`,
    reject,
  };
}

const NOT_TAKEN_WORDS: Readonly<Record<string, string>> = {
  held_os_layer_off:
    "Held: it was written while a session ran without the OS layer, so it acts only once an " +
    "operator confirms it on the command line.",
  not_bound: "Recorded only: it was not taken on a view of the item.",
  legacy_item: "Recorded only: the item does not say what a decision does.",
  order_too_long:
    "Recorded only: what the reopened attempt would be told is longer than its reviewer can " +
    "read whole, so nothing was reopened.",
  superseded:
    "Recorded only: a choice on another item reopened a module this item is about, so what it " +
    "said was no longer true.",
  module_reopened:
    "Recorded only: the module was reopened for its follow-up after the item was listed, so " +
    "the fix the item offered could no longer be ordered.",
  not_merged:
    "Recorded only: the module the choice would reopen has no merge on its last attempt, so " +
    "nothing could be reopened.",
};

/** What a decision on a sign-off item did not do, where its words differ from another item's. */
const SIGN_OFF_NOT_TAKEN_WORDS: Readonly<Record<string, string>> = {
  superseded:
    "Recorded only: a later sign-off item on the module replaced this one, so the values it " +
    "showed are no longer the module's.",
  // The item said why a reject records only: its one fix was ordered already, or it was not
  // merged then or the integration call was made. A module with no attempt left has its own.
  record_only_source:
    "Recorded only: as the item said, no fix could be ordered for the module (its one fix was " +
    "ordered already, or it was not merged then), so it stays not complete and its sign-off " +
    "owed.",
  no_attempt_left:
    "Recorded only: the module has no attempt left to fix its values at, so it stays not " +
    "complete and its sign-off owed.",
  order_too_long:
    "Recorded only: with your note, the fix's order would be longer than its reviewer can read " +
    "whole, so no fix was ordered; the module stays not complete and its sign-off owed.",
};

/**
 * The note on an open item a later one superseded: for a contract item, the item whose choice
 * reopened a module it is about; for a sign-off item, the module's later sign-off item.
 */
export function supersededWords(by: string, source?: QueueSource): string {
  if (source === "sign_off")
    return (
      `A later sign-off item on the module, ${by}, replaced this one: the values it shows are ` +
      "no longer the module's. A decision on it is recorded only; decide the later item."
    );
  return (
    `A choice on ${by} reopened a module this item is about, so what it says is no longer ` +
    "true. A decision on it is recorded only. The run lists the contract again if it still " +
    "fails once that module is merged again."
  );
}

/** How long a decision took, from when this server showed its view; or why none is recorded. */
export function reviewTimeWords(d: Decided): string {
  if (d.reviewTime === null)
    return (
      "None recorded: the decision was not made on a view this server showed and still held " +
      "(it was made on the command line, or the server had started again)."
    );
  const whole = Math.round(Number(d.reviewTime.value));
  const took =
    whole < 60
      ? `${String(whole)} s`
      : `${String(Math.floor(whole / 60))} min ${String(whole % 60)} s`;
  const said = `${took}, from when this server showed the item to when the decision was written.`;
  // A part's choice is left out of the one-minute rule (ARCH-130, ARCH-122): the server marks
  // none, and a line a run wrote before that still carries its mark, which no longer means it.
  if (d.position === "have" || d.position === "make" || d.position === "find") {
    if (d.decompositionDefect)
      return (
        `${said} The record marks it over one minute, as runs did before a part's choice was ` +
        `left out of the one-minute rule; ${PART_NOT_COUNTED}.`
      );
    return whole > 60
      ? `${said} A part's choice is not held to the one-minute rule: ${PART_NOT_COUNTED}.`
      : said;
  }
  return d.decompositionDefect
    ? `${said} Over one minute: the record marks the item a decomposition defect, a sign the ` +
        "design was split too coarsely to decide in a minute."
    : said;
}

/** Why a part's choice is not counted under the one-minute rule. */
const PART_NOT_COUNTED =
  "stating a part's values is data entry, not a sign that the design was split too coarsely";

/**
 * What the run did with a decision, from its own record of taking it; ``source`` is the item's,
 * where a sign-off item's words differ.
 */
export function takenWords(t: Taken, source?: QueueSource): string {
  const isSignatureItem = source === "sign_off";
  if (!t.acts) {
    const why = t.whyNot;
    const known =
      why === null
        ? undefined
        : ((isSignatureItem ? SIGN_OFF_NOT_TAKEN_WORDS[why] : undefined) ?? NOT_TAKEN_WORDS[why]);
    return known ?? `Recorded only (${why ?? "no reason recorded"}).`;
  }
  const done: Readonly<Record<Taken["effect"], string>> = {
    merge: "The run took it: the attempt it names was merged.",
    sign: "The run took it: the values the item shows are signed.",
    retry: "The run took it: the next attempt was ordered, told what the decision said.",
    fix: "The run took it: one fix was ordered.",
    end_subtask: "The run took it: the subtask ended rejected.",
    resize:
      "The run took it: the subtask waits while sizing's closing pass is ordered to write the " +
      "domain's value.",
    reopen:
      "The run took it: the other module was reopened for one more attempt, told the " +
      "interface's values.",
    release: "The run took it: the hold was released, and the plan runs as it stands.",
    end_run: "The run took it: the run ended with no module dispatched.",
    declare:
      "The run took it: what was stated of the part is written onto the design as fixed values " +
      "once every part is decided.",
    find: "The run took it: the system picks a part to buy and sizes it.",
    none: "The run took it; it changed nothing.",
  };
  const by = t.confirmedBy === null ? "" : ` Confirmed on the command line by ${t.confirmedBy}.`;
  if (t.effect === "reopen" && t.reopened === false)
    // The record gives no reopening: it is not yet written, or the run ended there (a record an
    // earlier version made) and no module could take it. Say only what the record shows.
    return (
      "The run took it, and no reopening of the module is on the record for it: the run writes " +
      "it next, or, in a record made by an earlier version, there was none to write." +
      by
    );
  if (isSignatureItem && t.effect === "reopen")
    return (
      "The run took it: the module was reopened for its one fix, told your note and the values " +
      "the item showed." +
      by
    );
  if (t.orderTooLong)
    return (
      "The run took it: the subtask ended rejected, and no session was started. What that " +
      "session would have been told was longer than its reviewer can read whole." +
      by
    );
  return done[t.effect] + by;
}

/**
 * The sentence a contract's or a system-scope item records in place of a diff, as it is written.
 * A commit id is 40 hexadecimal characters, or 64 in a repository of git's sha256 object format.
 */
const BRANCH_DIFF =
  /^The run branch from ([0-9a-f]{64}|[0-9a-f]{40}) to ([0-9a-f]{64}|[0-9a-f]{40}): see `git diff \1 \2` in the target repository\.$/;

/**
 * An item's artefact diff as the page shows it. Where the item records the run branch between two
 * commits in place of a diff, the page names both commits and no command: no screen shows a
 * terminal command. Any other diff is shown as recorded.
 */
export function diffWords(artefactDiff: string): string {
  const branch = BRANCH_DIFF.exec(artefactDiff);
  if (branch === null) return artefactDiff;
  return (
    `The run branch in the target repository, from commit ${branch[1] ?? ""} to commit ` +
    `${branch[2] ?? ""}. The item carries no diff of its own.`
  );
}

/**
 * A record's text as the screen shows it, without the architecture references it cites in
 * brackets ("(ARCH-110)"): they name a section of a specification, which tells a person deciding
 * nothing. The text is otherwise word for word as recorded.
 */
export function withoutReferences(text: string): string {
  return text.replace(/\s*\((?:ARCH-\d+)(?:,\s*ARCH-\d+)*\)/g, "").replace(/\s*\bARCH-\d+\b/g, "");
}

/** What a decision a part's item recorded chose, by its position, as a person says it. */
const DECIDED_PART: Readonly<Record<string, string>> = {
  have: "Have it",
  make: "Make it",
  find: "Buy",
};

/**
 * A recorded decision in plain words: "Approved", "Rejected: <note>", "Buy", "Chose sizing's
 * value". The queue's own line is kept as written, one fold away.
 */
export function decidedWords(d: {
  readonly decision: string;
  readonly position?: Position | null | undefined;
}): string {
  const said = /^(approve|reject|choose ([a-z_]+))(?::\s*([\s\S]*))?$/.exec(d.decision);
  if (said === null) return d.decision;
  const note = said[3] === undefined || said[3].trim() === "" ? "" : `: ${said[3]}`;
  if (said[1] === "approve") return `Approved${note}`;
  if (said[1] === "reject") return `Rejected${note}`;
  const position = d.position ?? said[2] ?? "";
  const part = DECIDED_PART[position];
  if (part !== undefined) return `${part}${note}`;
  const named = (POSITION_WORDS as Readonly<Record<string, string | undefined>>)[position];
  return named === undefined ? d.decision : `Chose ${named.toLowerCase()}${note}`;
}

/**
 * The line shown, never folded, on an item where neither approve nor reject acts in the run: a
 * decision is recorded only. On an item raised after its run's end, the run is over, and the line
 * says what the decision is for.
 */
export function recordsOnlyLine(source: QueueSource): string {
  if (source === "drawing_release")
    return "The run is over and nothing in it changes. Your approval signs this drawing off for release.";
  if (source === "bom_line")
    return (
      "The run is over and nothing in it changes. Your approval accepts a line that failed its " +
      "check; a rejection sends it back for the next run."
    );
  return "Records only: a decision here is recorded and changes nothing in the run.";
}
