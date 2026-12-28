/**
 * The task ledger as a person reads it: one row per design task, in plan order, saying where it
 * stands, how many of its tries it used, and what the physics gate and the review said of the
 * latest try. Each row opens its history, every ledger line of that task as written. The tasks'
 * ids and merge commits are in the technical details under the table.
 */
import { Fragment, useState } from "react";

import { Button } from "../../design/components/actions/Button";
import { Id } from "../../design/components/data/Id";
import { Term } from "../../design/components/help/Term";
import { GateOutcome, type GateMode } from "../../design/components/verdict/GateMode";
import { VerdictBadge } from "../../design/components/verdict/VerdictBadge";
import type { LedgerLine } from "../../api/records";
import { hrefFor } from "../../shell/route";
import {
  attemptsWords,
  type StageResult,
  stateWords,
  type SubtaskRow,
  subtaskLabel,
} from "./ledgerRows";

/** Why a review reached no verdict, for the causes whose words are plain; others as written. */
const NO_VERDICT_CAUSES: Readonly<Record<string, string>> = {
  invalid_verdict: "its answer was not a valid verdict",
  no_verdict: "the reviewer gave none",
  infrastructure: "the reviewer's session failed",
  context_exceeded: "the reviewer ran out of context",
  blocking_spec_defect: "the specification lacks an input",
};

function recorded(mode: GateMode, result: LedgerLine["review"], gate: boolean) {
  if (result === null) return <span className="pg-muted">none recorded</span>;
  if (result === "skipped")
    return <span className="pg-muted">{gate ? "skipped · gate off" : "skipped"}</span>;
  // A review that blocked reached no verdict: a state, drawn neutral, never a pass or a fail.
  if (result === "blocked")
    return <span className="pg-status">blocked: {NO_VERDICT_CAUSES.blocking_spec_defect}</span>;
  return gate ? <GateOutcome mode={mode} outcome={result} /> : <VerdictBadge verdict={result} />;
}

function Stage({
  result,
  mode,
  gate,
}: {
  readonly result: StageResult;
  readonly mode: GateMode;
  readonly gate: boolean;
}) {
  switch (result.kind) {
    case "recorded":
      return recorded(mode, result.result, gate);
    case "no-verdict":
      return (
        <span className="pg-muted">
          no verdict: {NO_VERDICT_CAUSES[result.cause] ?? result.cause.replaceAll("_", " ")}
        </span>
      );
    case "not-yet":
      return <span className="pg-muted">not yet</span>;
    case "not-run":
      return (
        <span className="pg-muted">
          <Term term="not-run">not run</Term>
        </span>
      );
    case "no-attempt":
      return <span className="pg-muted">no attempt yet</span>;
  }
}

/**
 * One stage of a row: the latest try's result, or the accepted try's where that is what the record
 * holds, named by its number; and below it the result of a later try that was refused.
 */
function RowStage({
  row,
  mode,
  gate,
}: {
  readonly row: SubtaskRow;
  readonly mode: GateMode;
  readonly gate: boolean;
}) {
  const refused = row.refused;
  return (
    <>
      <Stage result={gate ? row.gate : row.review} mode={mode} gate={gate} />
      {row.resultsOf !== null && (
        <span className="pg-ledger-sub"> at try {String(row.resultsOf)}</span>
      )}
      {refused !== null && (
        <div>
          <Stage result={gate ? refused.gate : refused.review} mode={mode} gate={gate} />
          <span className="pg-ledger-sub">
            {refused.attempt === null
              ? " at the follow-up, not accepted"
              : ` at try ${String(refused.attempt)}, not accepted`}
          </span>
        </div>
      )}
    </>
  );
}

function Standing({ row, run }: { readonly row: SubtaskRow; readonly run: string }) {
  const words = stateWords(row.state);
  const state = row.state;
  if (state.kind === "waiting" || state.kind === "sent" || state.kind === "decided")
    return (
      <span className="pg-ledger-state">
        <span>{words}</span>
        <a
          className="pg-hit"
          href={hrefFor(
            "collaboration",
            "approval-queue",
            new URLSearchParams({ run, item: state.itemId }),
          )}
        >
          Open the queue item
        </a>
      </span>
    );
  return <span className={state.kind === "merged" ? undefined : "pg-muted"}>{words}</span>;
}

function History({ row, mode }: { readonly row: SubtaskRow; readonly mode: GateMode }) {
  return (
    <div className="pg-table-wrap">
      <table className="pg-table pg-ledger-history" aria-label={`History of ${subtaskLabel(row)}`}>
        <thead>
          <tr>
            <th scope="col">Ledger line</th>
            <th scope="col">Tries</th>
            <th scope="col">Gate</th>
            <th scope="col">Review</th>
            <th scope="col">Merge commit</th>
          </tr>
        </thead>
        <tbody>
          {row.history.map(({ position, line }) => (
            <tr key={position}>
              <td className="pg-count">{position}</td>
              <td className="pg-count">
                {line.attempts}
                {line.id !== row.id && (
                  <span className="pg-ledger-sub"> before it was started again</span>
                )}
              </td>
              <td>
                {recorded(mode, line.gate, true)}
                {line.followUpGate != null && (
                  <div>
                    {recorded(mode, line.followUpGate, true)}
                    <span className="pg-ledger-sub"> at the follow-up</span>
                  </div>
                )}
              </td>
              <td>
                {recorded(mode, line.review, false)}
                {line.followUpReview != null && (
                  <div>
                    {recorded(mode, line.followUpReview, false)}
                    <span className="pg-ledger-sub"> at the follow-up</span>
                  </div>
                )}
              </td>
              <td>
                {line.mergeCommit === null ? (
                  <span className="pg-muted">none</span>
                ) : (
                  <Id value={line.mergeCommit.slice(0, 7)} copy={false} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const COLUMNS = 6;

/**
 * The folded ledger. ``run`` is the run's key, for the queue item's link; ``lines`` the number
 * of ledger lines the rows were folded from.
 */
export function LedgerTable({
  rows,
  lines,
  mode,
  run,
}: {
  readonly rows: readonly SubtaskRow[];
  readonly lines: number;
  readonly mode: GateMode;
  readonly run: string;
}) {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const toggle = (id: string) => {
    setOpen((was) => {
      const next = new Set(was);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  };
  return (
    <>
      <p className="pg-panel-note">
        One row per <Term term="design-task">design task</Term>, in the order the run planned them.
        Gate and review are the latest <Term term="try">try</Term>'s, unless a try is named beside
        them.
      </p>
      <details className="pg-details">
        <summary>Details</summary>
        <p className="pg-panel-note">
          Folded from {lines} ledger lines; each row's history shows every line.
        </p>
      </details>
      <div className="pg-table-wrap" role="region" aria-label="Task ledger table" tabIndex={0}>
        <table className="pg-table" aria-label="Task ledger">
          <thead>
            <tr>
              <th scope="col">Design task</th>
              <th scope="col">Status</th>
              <th scope="col">Tries used</th>
              <th scope="col">Physics gate</th>
              <th scope="col">Review</th>
              <th scope="col">
                <span className="pg-visually-hidden">History</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const shown = open.has(row.id);
              const label = subtaskLabel(row);
              return (
                <Fragment key={row.id}>
                  <tr data-subtask={row.id}>
                    <td>
                      <span className="pg-ledger-name">
                        <span>{label}</span>
                        <span className="pg-ledger-sub">
                          Design task {row.position} of {row.of}
                          {row.restarts > 0 &&
                            ` · started again ${row.restarts === 1 ? "once" : `${String(row.restarts)} times`}`}
                        </span>
                      </span>
                    </td>
                    <td>
                      <Standing row={row} run={run} />
                    </td>
                    <td className="pg-count">{attemptsWords(row)}</td>
                    <td>
                      <RowStage row={row} mode={mode} gate />
                    </td>
                    <td>
                      <RowStage row={row} mode={mode} gate={false} />
                    </td>
                    <td>
                      <Button
                        size="sm"
                        expanded={shown}
                        onClick={() => {
                          toggle(row.id);
                        }}
                      >
                        {shown ? "Hide history" : `History · ${String(row.history.length)}`}
                        <span className="pg-visually-hidden"> of {label}</span>
                      </Button>
                    </td>
                  </tr>
                  {shown && (
                    <tr className="pg-ledger-history-row">
                      <td colSpan={COLUMNS}>
                        <History row={row} mode={mode} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <details className="pg-details pg-technical">
        <summary>Technical details</summary>
        <dl className="pg-facts">
          {rows.map((row) => (
            <Fragment key={row.id}>
              <dt>{subtaskLabel(row)}</dt>
              <dd>
                <Id value={row.id} copy={false} />
                {row.mergeCommit !== null && (
                  <>
                    {" "}
                    · merge commit <Id value={row.mergeCommit.slice(0, 7)} copy={false} />
                  </>
                )}
              </dd>
            </Fragment>
          ))}
        </dl>
      </details>
    </>
  );
}
