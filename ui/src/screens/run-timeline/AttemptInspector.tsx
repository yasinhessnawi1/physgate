/**
 * One try, inspected: which AI agent made it, how long its sessions ran, the physics gate's checks
 * of it (identical passes counted on one line, unchecked after the separator), its reviews, and,
 * for each check that failed, the gate's own message with the recorded value and bound. A broken
 * or missing seal on a session's transcript is said loudly; a seal that holds is quiet, inside the
 * technical details with every id and model. "Repairs used up" is said only where the queue
 * recorded it.
 */
import type { Result } from "../../api/client";
import { getLines } from "../../api/client";
import type { RunEvent } from "../../api/events";
import { type QueueListing, trajectoryPath } from "../../api/queue";
import type { RunConfig } from "../../api/records";
import type { GateCheck, SessionTrace, StepTiming, Trace } from "../../api/run";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { sourceAttribute } from "../../design/components/data/source";
import { Term } from "../../design/components/help/Term";
import { Inspector, InspectorSection } from "../../design/components/layout/Inspector";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import { StatusTag } from "../../design/components/status/StatusTag";
import { GateOutcome } from "../../design/components/verdict/GateMode";
import { Tally } from "../../design/components/verdict/Tally";
import { VerdictBadge } from "../../design/components/verdict/VerdictBadge";
import { tallyOfChecks } from "../../design/tally";
import { aiAgentOf } from "../../words/actors";
import { compactionsText } from "../../words/review";
import { countOf } from "../../words/count";
import { checkWords } from "../../words/checks";
import { clockTime } from "../../words/runs";
import { durationWords } from "../../words/standing";
import { ActorTag } from "../common/ActorTag";
import { Bound, CheckName, checkId, Measured, sentenceOf, subjectOf } from "../common/checks";
import { allItems } from "../common/queueItems";
import { useResult } from "../common/useResult";
import { runSource } from "../common/runs";
import { gateReading, readingWords } from "./gate";
import { escalatedItemOf, repairsUsedUp } from "./usedUp";

/** A session in words: whose, for which try, numbered when the try had more than one. */
export function sessionLabel(
  role: string | undefined,
  attempt: number,
  index: number,
  count: number,
): string {
  const whose =
    role === undefined
      ? "An AI agent's session"
      : `The ${role.replaceAll("_", " ")} AI agent's session`;
  const which = count > 1 ? ` ${String(index + 1)} of ${String(count)}` : "";
  return `${whose}${which} for try ${String(attempt)}`;
}

/**
 * The sessions of a try the log started and recorded no end of, in words; ``null`` when every
 * start has its end. A session's start is the try's spawn stage in the log, its end the
 * session-ended line the trace lists; a session killed, or cut off by a halt, writes no end, so it
 * would otherwise not be listed at all. Which start lacks its end is not in the record, so the
 * line gives every start's time and the two counts, and pairs none.
 */
export function unendedWords(
  steps: readonly StepTiming[],
  sessions: readonly SessionTrace[],
  subtask: string,
  attempt: number,
): string | null {
  const starts = steps
    .filter((s) => s.stage === "spawn" && s.subtask === subtask && s.attempt === attempt)
    .sort((x, y) => x.seq - y.seq);
  const ends = sessions.filter((s) => s.subtask === subtask && s.attempt === attempt).length;
  const missing = starts.length - ends;
  if (missing <= 0) return null;
  const times = starts.map((s) => clockTime(s.entered)).join(", ");
  const entered = starts.length === 1 ? "once" : `${String(starts.length)} times`;
  return (
    `${countOf(missing, "session")} of try ${String(attempt)} recorded no end: the log ` +
    `starts a session ${entered} for it (at ${times}) and records ` +
    `${countOf(ends, "session end")}. A session with no end is still running, or was stopped ` +
    "before it could record one, as a halted or killed run leaves it."
  );
}

/**
 * One session as a person reads it: whose it was and for which try, how it ended and how long it
 * ran. Its id is not here: it is in the technical details.
 */
export function SessionWords({
  session: s,
  role,
  index,
  count,
}: {
  readonly session: SessionTrace;
  readonly role: string | undefined;
  readonly index: number;
  readonly count: number;
}) {
  return (
    <span className="pg-list-row-main">
      <span>
        {sessionLabel(role, s.attempt ?? 0, index, count)}
        {s.outcome === "completed" ? " ended" : ` ended as ${s.outcome}`}
        {s.cause === null ? "" : ` (${s.cause})`}
        {s.wallClockS !== null && ` after ${durationWords(s.wallClockS)}`}
      </span>
    </span>
  );
}

/** What reading a session's sealed transcript found: still reading, the seal holds, or not. */
export type SealRead =
  null | { readonly ok: true } | { readonly ok: false; readonly error: string };

/**
 * A seal as the page shows it. A seal that holds says nothing where a person reads: its quiet tag
 * is inside the technical details. A seal that does not hold (broken, or no sealed transcript at
 * all) is said loudly, outside every fold. ``place`` is where this copy is drawn.
 */
export function SealView({
  read,
  place,
}: {
  readonly read: SealRead;
  readonly place: "loud" | "quiet";
}) {
  if (read === null)
    return place === "quiet" ? <span className="pg-muted">Checking the seal…</span> : null;
  if (read.ok) return place === "quiet" ? <StatusTag status="seal-holds" /> : null;
  if (place === "quiet") return <span className="pg-muted">{read.error}</span>;
  const none = read.error.includes("no sealed trajectory");
  return (
    <span className="pg-seal-refused" title={read.error}>
      <StatusTag status={none ? "seal-none" : "seal-tampered"} />
      <span className="pg-panel-note">
        {none
          ? " The record of this session's work is missing."
          : " The AI agent's record of this try is damaged or changed."}
      </span>
    </span>
  );
}

function useSeal(base: string, session: string): SealRead {
  const read = useResult(
    () => getLines(trajectoryPath(base, session), (v) => v),
    trajectoryPath(base, session),
  );
  if (read === null) return null;
  return read.ok ? { ok: true } : { ok: false, error: read.refusal.error };
}

/** One session: its words and, when its seal does not hold, the warning; its id and seal folded. */
function SessionRow({
  base,
  session,
  role,
  index,
  count,
}: {
  readonly base: string;
  readonly session: SessionTrace;
  readonly role: string | undefined;
  readonly index: number;
  readonly count: number;
}) {
  const seal = useSeal(base, session.sessionId);
  return (
    <li className="pg-list-row pg-session-row">
      <SessionWords session={session} role={role} index={index} count={count} />
      <SealView read={seal} place="loud" />
      <details className="pg-details pg-technical">
        <summary>Technical details</summary>
        <dl className="pg-facts">
          <dt>Session id</dt>
          <dd>
            <Id value={session.sessionId} />
          </dd>
          {session.wallClockS !== null && (
            <>
              <dt>Ran for</dt>
              <dd>
                <Quantity value={session.wallClockS} unit="s" />
              </dd>
            </>
          )}
          <dt>
            <Term term="sealed">Seal</Term>
          </dt>
          <dd>
            <SealView read={seal} place="quiet" />
          </dd>
        </dl>
        <p className="pg-panel-note">
          A sealed transcript is read whole and matched to its digest.
        </p>
      </details>
    </li>
  );
}

type ReviewLine = Extract<RunEvent, { readonly kind: "review_ran" }>;

/**
 * The reviews the log recorded of a try, each by its finding and verdict. With none, it says only
 * that none is recorded: why none ran is not in the log, so the interface does not guess (a gate
 * failure in the same try is not a reason it can give). Each review's model is in the technical
 * details.
 */
export function Reviews({ reviews }: { readonly reviews: readonly ReviewLine[] }) {
  if (reviews.length === 0)
    return <p className="pg-muted">Not run: no review is recorded for this try.</p>;
  return (
    <ul className="pg-list">
      {reviews.map((r) => (
        <li key={r.seq} className="pg-list-row">
          <span className="pg-list-row-main">
            <span>{r.finding ?? "No finding recorded"}</span>
            {r.compactions !== null && (
              <span className="pg-panel-note">{compactionsText(r.compactions)}</span>
            )}
          </span>
          {r.verdict === "pass" || r.verdict === "fail" ? (
            <VerdictBadge verdict={r.verdict} />
          ) : (
            <span className="pg-status">Review: {r.verdict}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Checks that passed with the same name, subject and mode, counted on one line. */
export interface PassGroup {
  readonly key: string;
  readonly first: GateCheck;
  readonly count: number;
}

/**
 * The judged checks with identical passes counted together: "Closed-form laws · the module ✓ 8".
 * Only passes are counted together; a failure or a warning keeps its own line, in its place.
 */
export function groupPasses(
  judged: readonly GateCheck[],
): readonly (PassGroup | { readonly key: string; readonly check: GateCheck })[] {
  const out: (PassGroup | { key: string; check: GateCheck })[] = [];
  const at = new Map<string, number>();
  judged.forEach((c, i) => {
    if (c.outcome !== "pass") {
      out.push({ key: `j${String(i)}`, check: c });
      return;
    }
    const key = `${c.name}|${subjectOf(c)}|${c.mode}`;
    const found = at.get(key);
    const was = found === undefined ? undefined : out[found];
    if (was !== undefined && "count" in was) {
      out[found ?? 0] = { ...was, count: was.count + 1 };
      return;
    }
    at.set(key, out.length);
    out.push({ key: `p${key}`, first: c, count: 1 });
  });
  return out;
}

export function AttemptInspector({
  base,
  config,
  subtask,
  attempt,
  name,
  role,
  runLabel,
  events,
  checks,
  trace,
  queue,
}: {
  readonly base: string;
  readonly config: RunConfig;
  readonly subtask: string;
  readonly attempt: number;
  readonly name: string;
  readonly role: string | undefined;
  readonly runLabel: string;
  readonly events: readonly RunEvent[];
  readonly checks: readonly GateCheck[];
  readonly trace: Result<Trace> | null;
  readonly queue: Result<QueueListing> | null;
}) {
  const source = runSource(config);
  const mine = checks.filter((c) => c.subtask === subtask && c.attempt === attempt);
  const judged = mine.filter((c) => c.outcome !== "unchecked");
  const unchecked = mine.filter((c) => c.outcome === "unchecked");
  const failed = mine.filter((c) => c.outcome === "fail");
  const skipped = events.some(
    (e) => e.kind === "gate_skipped" && e.subtask === subtask && e.attempt === attempt,
  );
  const reading = gateReading(config.gateMode, mine, skipped);
  const reviews = events.flatMap((e) =>
    e.kind === "review_ran" && e.subtask === subtask && e.attempt === attempt ? [e] : [],
  );
  const lastAttempt = Math.max(
    0,
    ...events.flatMap((e) =>
      "attempt" in e && "subtask" in e && e.subtask === subtask ? [e.attempt] : [],
    ),
  );
  // Said only where the queue recorded it: the budget itself is a harness constant, not a record.
  // Once the item is decided it leaves the open list, so its record is read from the item views.
  const listing = queue?.ok === true ? queue.value : null;
  const itemId = escalatedItemOf(events, subtask);
  const decidedHere =
    listing !== null && itemId !== null && listing.decided.some((d) => d.itemId === itemId);
  const total = listing === null ? 0 : listing.open.length + listing.decided.length;
  const views = useResult(
    decidedHere ? () => allItems(base, total) : null,
    `${base}/queue/items/${String(total)}`,
  );
  const usedUp =
    attempt === lastAttempt &&
    repairsUsedUp(listing, views?.ok === true ? views.value : null, itemId, subtask);
  const sessions =
    trace?.ok === true
      ? trace.value.sessions.filter((s) => s.subtask === subtask && s.attempt === attempt)
      : [];
  const unended =
    trace?.ok === true
      ? unendedWords(trace.value.steps, trace.value.sessions, subtask, attempt)
      : null;
  const model = role === undefined ? undefined : config.roleModels[role];
  const reviewModels = [
    ...new Set(reviews.flatMap((r) => (r.reviewerModel === null ? [] : [r.reviewerModel]))),
  ];
  return (
    <Inspector
      label="Attempt inspector"
      crumbs={[runLabel, name, `Try ${String(attempt)}`]}
      title={`${name} · try ${String(attempt)}${usedUp ? " · repairs used up" : ""}`}
    >
      <div className="pg-try-inspector" data-source={sourceAttribute(source)}>
        <InspectorSection label="Try">
          <dl className="pg-facts">
            <dt>
              <Term term="ai-agent">AI agent</Term>
            </dt>
            <dd>
              {role === undefined ? (
                <span className="pg-muted">no role recorded</span>
              ) : (
                <ActorTag actor={aiAgentOf(role, model)} size="sm" />
              )}
            </dd>
            <dt>
              <Term term="try">Try</Term>
            </dt>
            <dd>
              Try {attempt}
              {usedUp ? " · repairs used up" : ""}
            </dd>
            <dt>
              <Term term="physics-gate">Physics gate</Term>
            </dt>
            <dd>{readingWords(reading)}</dd>
          </dl>
        </InspectorSection>
        <InspectorSection label="Sessions">
          {trace === null ? (
            <LoadingState reading="the run's trace" rows={1} />
          ) : !trace.ok ? (
            <ErrorState title="The sessions could not be read" {...trace.refusal} />
          ) : sessions.length === 0 && unended === null ? (
            <p className="pg-muted">No session of this try is recorded.</p>
          ) : (
            <>
              {sessions.length > 0 && (
                <ul className="pg-list">
                  {sessions.map((s, index) => (
                    <SessionRow
                      key={s.sessionId}
                      base={base}
                      session={s}
                      role={role}
                      index={index}
                      count={sessions.length}
                    />
                  ))}
                </ul>
              )}
              {unended !== null && <p className="pg-session-unended">{unended}</p>}
            </>
          )}
        </InspectorSection>
        <InspectorSection label="Gate checks">
          {config.gateMode === "off" || skipped ? (
            <p className="pg-muted">The physics gate did not run on this try.</p>
          ) : mine.length === 0 ? (
            <p className="pg-muted">No gate check is recorded for this try.</p>
          ) : (
            <>
              <Tally {...tallyOfChecks(mine)} observed={config.gateMode === "observe"} compact />
              <ul className="pg-list">
                {groupPasses(judged).map((g) =>
                  "check" in g ? (
                    <li key={g.key} className="pg-list-row">
                      <span className="pg-list-row-main">
                        <CheckName check={g.check} />
                      </span>
                      <GateOutcome mode={g.check.mode} outcome={g.check.outcome} />
                    </li>
                  ) : (
                    <li key={g.key} className="pg-list-row">
                      <span className="pg-list-row-main">
                        <CheckName check={g.first} />
                      </span>
                      <span className="pg-figure-line">
                        <GateOutcome mode={g.first.mode} outcome="pass" />
                        {g.count > 1 && <span className="pg-count">{g.count} times</span>}
                      </span>
                    </li>
                  ),
                )}
              </ul>
              {unchecked.length > 0 && (
                <>
                  <hr className="pg-sep" />
                  <ul className="pg-list" aria-label="Unchecked">
                    {unchecked.map((c, i) => (
                      <li key={`u${String(i)}`} className="pg-list-row">
                        <span className="pg-list-row-main">
                          <CheckName check={c} />
                        </span>
                        <VerdictBadge verdict="unchecked" />
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </>
          )}
        </InspectorSection>
        <InspectorSection label="Reviews">
          <Reviews reviews={reviews} />
        </InspectorSection>
        {failed.length > 0 && (
          <InspectorSection
            label={config.gateMode === "observe" ? "Why it would have failed" : "Why it failed"}
          >
            <ul className="pg-list">
              {failed.map((c, i) => (
                <li key={`f${String(i)}`} className="pg-why-item">
                  <p className="pg-why">{sentenceOf(c.message)}</p>
                  <dl className="pg-facts">
                    <dt>Check</dt>
                    <dd>
                      <CheckName check={c} />
                    </dd>
                    <dt>Measured</dt>
                    <dd>
                      <Measured check={c} />
                    </dd>
                    <dt>Bound</dt>
                    <dd>
                      <Bound check={c} />
                    </dd>
                  </dl>
                </li>
              ))}
            </ul>
          </InspectorSection>
        )}
        <details className="pg-details pg-technical">
          <summary>Technical details</summary>
          <dl className="pg-facts">
            <dt>Design task id</dt>
            <dd>
              <Id value={subtask} />
            </dd>
            <dt>AI model</dt>
            <dd className="mono">{model ?? "not recorded"}</dd>
            {reviewModels.length > 0 && (
              <>
                <dt>Reviewer model</dt>
                <dd className="mono">{reviewModels.join(", ")}</dd>
              </>
            )}
          </dl>
          {mine.length > 0 && (
            <ul className="pg-list" aria-label="Check ids">
              {mine.map((c, i) => (
                <li key={`id${String(i)}`} className="pg-list-row">
                  <span className="pg-list-row-main">
                    {checkWords(c.name).name}
                    <Id value={checkId(c)} copy={false} />
                  </span>
                </li>
              ))}
            </ul>
          )}
          <SourceChip {...source} />
        </details>
      </div>
    </Inspector>
  );
}
