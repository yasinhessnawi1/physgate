/**
 * One queue item as a person decides it, shown short first: what kind of item it is, what it is
 * about, one line saying what it is for, and, never folded, every line a person must not miss (a
 * verdict that did not pass, a transcript that does not hold its seal, a decision that is recorded
 * only, a run that is over, an item replaced by a later one). Then the decision, or the way to
 * take it. Why a person is asked, what triggered it and what each verb will do are one "Why?"
 * away; the item's id, digest, the record's own words and the transcripts' seals are under
 * "Technical details". A decided item shows its decision in words, who decided and when, what the
 * run did with it, and no way to decide again; the queue's own line is kept as written, folded.
 */
import { Fragment, type ReactNode } from "react";

import { AFTER_RUN_SOURCES, type Decided, type ItemView, offeredPositions } from "../../api/queue";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { type Source, sourceAttribute } from "../../design/components/data/source";
import { Term } from "../../design/components/help/Term";
import { StatusTag } from "../../design/components/status/StatusTag";
import { deciderActor } from "../../words/actors";
import { nodeLabel, quantityLabel } from "../../words/humanise";
import {
  chooseWords,
  consequenceWords,
  decidedWords,
  diffWords,
  POSITION_WORDS,
  queueHeadline,
  recordsOnlyLine,
  reviewTimeWords,
  SOURCE_WORDS,
  supersededWords,
  takenWords,
} from "../../words/queue";
import { statedWords } from "../../words/parts";
import { dayAndMinute, utc } from "../../words/runs";
import { decisionPendingWords, type Phase } from "../../words/standing";
import { ActorTag } from "../common/ActorTag";
import { Finding, findingVerdict } from "./Finding";
import { SEAL_TAG, sealBroken, sealLine } from "./model";
import { RunPhaseContext } from "./runPhase";

export function QueueItem({
  view,
  decided,
  source,
  subtaskName,
  name,
  drawingHref,
  supersededBy,
  phase,
  children,
}: {
  readonly view: ItemView;
  readonly decided: Decided | undefined;
  readonly source: Source;
  readonly subtaskName: string;
  /** What the item is about in a person's words (a part's name), where it is not the task's. */
  readonly name?: string | undefined;
  /** Where the drawing a drawing's item signs is shown, to look at before deciding. */
  readonly drawingHref?: string | undefined;
  /** The item whose choice reopened a module this one is about, when a reopen superseded it. */
  readonly supersededBy?: string | undefined;
  /**
   * Where the item's run stands, once read: on a run that is not going, one line beside the
   * decision says a decision is recorded now and taken up when the run is resumed.
   */
  readonly phase?: Phase | undefined;
  readonly children?: ReactNode;
}) {
  const { item } = view;
  // A part's item says what each choice does beside its choices; approve and reject decide no part.
  const consequence = item.source === "parts" ? null : item.consequence;
  const words = SOURCE_WORDS[item.source];
  const afterRun = AFTER_RUN_SOURCES.includes(item.source);
  // An item raised after its run's end changes nothing in the run, by its own record: no line
  // says a decision on it is taken up when the run is resumed.
  const pending = phase === undefined || afterRun ? null : decisionPendingWords(phase);
  const verdict = findingVerdict(item.source, item.itemId);
  // Neither verb acts in the run: the item says approve and reject both record only. A part's
  // item is decided by its choices instead, and an item that says nothing of what a decision
  // does (a run that only records) is not said to here.
  const recordsOnly =
    consequence !== null &&
    supersededBy === undefined &&
    consequence.onApprove === "record_only" &&
    consequence.onReject === "record_only";
  // Approve alone records only, for a reason the item gives (the gate refused the try, say):
  // that is said unfolded too, so a page that cannot decide still shows it.
  const approveRecordsOnly =
    consequence !== null &&
    supersededBy === undefined &&
    !recordsOnly &&
    consequence.onApprove === "record_only"
      ? consequenceWords(consequence).approve
      : null;
  const about = name ?? subtaskName;
  return (
    <section
      className="pg-queue-item"
      aria-labelledby="pg-queue-decision"
      data-source={sourceAttribute(source)}
    >
      {/* No actor is named here: the queue's record of an item says when it was raised and from
          which source, not by whom, and the interface shows only what a record says. */}
      <div className="pg-queue-over">
        <span className="pg-panel-over">{words.kind}</span>
        <span className="pg-panel-note" title={utc(item.ts)}>
          {dayAndMinute(item.ts)}
        </span>
      </div>
      <h2 className="pg-queue-decision" id="pg-queue-decision">
        {queueHeadline(item)}
      </h2>
      <p className="pg-queue-about">{about}</p>
      <p className="pg-queue-lead">{words.lead}</p>
      {verdict !== null && (
        <p className="pg-queue-verdict" role="note">
          <strong className="pg-queue-finding-verdict">{verdict}</strong>
        </p>
      )}
      {recordsOnly && (
        <p className="pg-queue-records-only" role="note">
          {recordsOnlyLine(item.source)}
        </p>
      )}
      {approveRecordsOnly !== null && (
        <p className="pg-queue-records-only pg-queue-approve-records-only" role="note">
          {approveRecordsOnly}
        </p>
      )}
      {sealBroken(view) && (
        <p className="pg-queue-seal-broken" role="alert">
          {sealLine(view)}
        </p>
      )}
      {drawingHref !== undefined && (
        <p className="pg-queue-drawing-link">
          <a className="pg-hit" href={drawingHref}>
            Look at the drawing
          </a>
        </p>
      )}
      {/* The decision, or the way to take it, before anything folded: in view when the item
          opens, however long what triggered it is. */}
      {decided !== undefined ? (
        <section className="pg-card pg-panel" aria-label="Decision">
          <h3 className="pg-section-label">
            <span>Decision</span>
            <StatusTag status="resolved" />
          </h3>
          <dl className="pg-facts">
            <dt>Decision</dt>
            <dd className="pg-queue-decision-said">{decidedWords(decided)}</dd>
            <dt>Decided by</dt>
            <dd>
              <ActorTag actor={deciderActor(decided.resolvedBy)} size="sm" />
            </dd>
            <dt>When</dt>
            <dd className="pg-queue-decided-at" title={utc(decided.ts)}>
              {dayAndMinute(decided.ts)}
            </dd>
            {decided.taken !== null && (
              <>
                <dt>What the run did</dt>
                <dd className="pg-queue-taken">{takenWords(decided.taken, item.source)}</dd>
              </>
            )}
            {decided.parts !== undefined && decided.parts !== null && (
              <>
                <dt>What was stated</dt>
                <dd className="pg-queue-stated">{statedWords(decided.parts)}</dd>
              </>
            )}
            {/* How long it took, only where the record holds it: nothing recorded is not said. */}
            {decided.reviewTime !== null && (
              <>
                <dt>Time to decide</dt>
                <dd className="pg-queue-review-time">{reviewTimeWords(decided)}</dd>
              </>
            )}
          </dl>
          {decided.flag !== null && (
            <p className="pg-queue-flag" role="note">
              Marked by the queue: {decided.flag}
            </p>
          )}
        </section>
      ) : (
        <>
          {supersededBy !== undefined && (
            <p className="pg-queue-superseded" role="note">
              {supersededWords(supersededBy, item.source)}
            </p>
          )}
          {pending !== null && (
            <p className="pg-queue-pending" role="note">
              {pending}
            </p>
          )}
          <RunPhaseContext.Provider value={phase}>{children}</RunPhaseContext.Provider>
        </>
      )}
      <details className="pg-details pg-queue-why">
        <summary>Why?</summary>
        <dl className="pg-facts">
          <dt>Why you are asked</dt>
          <dd>{words.why}</dd>
          <dt>What it is about</dt>
          <dd>{subtaskName}</dd>
          <dt>What triggered it</dt>
          <dd className="pg-queue-finding">
            <Finding
              text={item.triggeringFinding}
              source={item.source}
              itemId={item.itemId}
              withVerdict={false}
            />
          </dd>
          {consequence !== null && supersededBy === undefined && (
            <>
              <dt>If you approve</dt>
              <dd className="pg-queue-on-approve">{consequenceWords(consequence).approve}</dd>
              <dt>If you reject</dt>
              <dd className="pg-queue-on-reject">{consequenceWords(consequence).reject}</dd>
              {offeredPositions(item.source).map((position) => {
                const effect = consequence.onChoose?.[position];
                return (
                  effect !== undefined && (
                    <Fragment key={position}>
                      <dt>If you choose {POSITION_WORDS[position].toLowerCase()}</dt>
                      <dd className="pg-queue-on-choose">{chooseWords(consequence, effect)}</dd>
                    </Fragment>
                  )
                );
              })}
            </>
          )}
        </dl>
        <p className="pg-panel-note">
          Your decision is checked against exactly this view: if the item or a{" "}
          <Term term="sealed">seal</Term> changes before you confirm, the server refuses it.
        </p>
      </details>
      {item.quantities.length > 0 && (
        <section className="pg-card pg-panel" aria-label="Evidence">
          <h3 className="pg-section-label">Evidence</h3>
          <ul className="pg-list">
            {item.quantities.slice(0, 3).map((cited) => (
              <li key={`${cited.nodeId}/${cited.name}`} className="pg-list-row">
                <span className="pg-list-row-main">
                  {quantityLabel(cited.name)} · {nodeLabel(cited.nodeId)}
                </span>
                <Quantity {...cited.q} />
                <SourceChip {...source} compact />
              </li>
            ))}
          </ul>
        </section>
      )}
      {item.artefactDiff !== "" && (
        <details className="pg-details">
          <summary>What changed in the files, as recorded</summary>
          <pre className="pg-pre pg-queue-diff" tabIndex={0} aria-label="The change as recorded">
            {diffWords(item.artefactDiff)}
          </pre>
        </details>
      )}
      <details className="pg-details pg-queue-tech">
        <summary>Technical details</summary>
        <dl className="pg-facts">
          <dt>Item</dt>
          <dd>
            <Id value={item.itemId} />
          </dd>
          <dt>Item digest</dt>
          <dd>
            <Id value={view.itemSha256} />
          </dd>
          <dt>Kind</dt>
          <dd>
            <Id value={item.source} copy={false} />
          </dd>
          <dt>Design task</dt>
          <dd>
            <Id value={item.subtaskId} copy={false} />
          </dd>
          {item.quantities.slice(0, 3).map((cited) => (
            <Fragment key={`${cited.nodeId}/${cited.name}`}>
              <dt>{quantityLabel(cited.name)}</dt>
              <dd>
                <Id value={`${cited.nodeId} · ${cited.name}`} copy={false} />
              </dd>
            </Fragment>
          ))}
          {decided !== undefined && (
            <>
              <dt>Recorded as</dt>
              <dd className="mono pg-queue-decided-text">{decided.decision}</dd>
            </>
          )}
        </dl>
        <div className="pg-queue-raw">
          <p className="pg-panel-note">The item's text, as the queue recorded it.</p>
          <pre className="pg-pre" tabIndex={0} aria-label="The item's text as recorded">
            {item.decisionRequired}
          </pre>
        </div>
        <details className="pg-details pg-seals">
          <summary>{sealLine(view)}</summary>
          <ul className="pg-list">
            {view.trajectories.map((t, i) => (
              <li key={`${String(i)}-${t.link}`} className="pg-list-row" data-status={t.status}>
                <span className="pg-transcript-session">{t.sessionId ?? t.link}</span>
                <StatusTag status={SEAL_TAG[t.status]} />
              </li>
            ))}
          </ul>
        </details>
      </details>
    </section>
  );
}
