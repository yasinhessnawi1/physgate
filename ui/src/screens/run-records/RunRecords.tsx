/**
 * Everything one run wrote, read end to end. At the top, three figures: what it cost (at least,
 * when the cost is a lower bound), how long it ran, and how many AI sessions it used. Then how the
 * run was set up, in plain rows, with the manifest, commits, digests and seed in its technical
 * details; what it cost at a chosen price sheet and its AI usage by design task and try; its task
 * ledger; its sealed transcripts with their seals; the gate's records; and the decision sequence.
 * A record the server refuses is shown as the refusal, with its reason, and nothing of it is
 * shown partial.
 */
import { costDecimals, countOf } from "../../words/count";
import { Fragment, useEffect, useState } from "react";

import { getText } from "../../api/client";
import { runEvent } from "../../api/events";
import { queueListing, trajectoryPath } from "../../api/queue";
import {
  costRecord,
  gateEventLine,
  ledgerLine,
  priceDates,
  type RunConfig,
} from "../../api/records";
import {
  decisions as decisionSequence,
  type RunStatus,
  tokens as tokenAccount,
} from "../../api/run";
import { Button } from "../../design/components/actions/Button";
import { Figure } from "../../design/components/data/Figure";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { sourceAttribute } from "../../design/components/data/source";
import { Term } from "../../design/components/help/Term";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  type Refusal,
} from "../../design/components/status/States";
import { StatusTag } from "../../design/components/status/StatusTag";
import { OsLayerBadge } from "../../design/components/system/OsLayerBadge";
import { GateModeBadge, GateOutcome } from "../../design/components/verdict/GateMode";
import { Tally } from "../../design/components/verdict/Tally";
import { tallyOfChecks } from "../../design/tally";
import type { ViewProps } from "../../shell/header";
import { checkWords } from "../../words/checks";
import { modelNames, nodeLabel } from "../../words/humanise";
import { clockTime, instant, type RunLabel } from "../../words/runs";
import { reviewedByWords, reviewersOff, switchedOffWords } from "../../words/runSettings";
import { durationWords } from "../../words/standing";
import { CostCaveat } from "../common/cost";
import { EngineWords } from "../common/engine";
import { useJson, useLines } from "../common/read";
import { taskNames } from "../common/rows";
import { RunSwitcher } from "../common/RunSwitcher";
import { phaseOfResult, runKey, runSource, useChosenRun } from "../common/runs";
import { useResult } from "../common/useResult";
import { attributionLabels, sessionsCounted, TokensCard } from "./Cards";
import "./records.css";
import { LedgerTable } from "./Ledger";
import { foldLedger } from "./ledgerRows";

const AREA = "home";
const SLUG = "run-records";
/** How many transcripts are read and checked against their seal without being asked. */
const FIRST_SEALS = 5;

/**
 * Whether the server refused a transcript over its seal: it holds other bytes than the sealed
 * ones, or it is gone. Any other refusal says nothing of the seal. The server sends a transcript
 * only once its bytes matched, so its lines are not read here.
 */
function sealRefused({ status, error, context }: Refusal): boolean {
  if (status !== 422) return false;
  return (
    (context.sealed !== undefined && context.found !== undefined) ||
    error === "a sealed trajectory is gone"
  );
}

function Seal({
  base,
  session,
  auto,
}: {
  readonly base: string;
  readonly session: string;
  readonly auto: boolean;
}) {
  const [asked, setAsked] = useState(auto);
  const read = useResult(
    asked ? () => getText(trajectoryPath(base, session)) : null,
    trajectoryPath(base, session),
  );
  if (!asked)
    return (
      <Button
        size="sm"
        onClick={() => {
          setAsked(true);
        }}
      >
        Check this seal
      </Button>
    );
  if (read === null) return <span className="pg-muted">Checking the seal…</span>;
  if (read.ok)
    return (
      <span className="pg-figure-line">
        <StatusTag status="seal-holds" />
        <span className="pg-panel-note">read whole; it matched its seal</span>
      </span>
    );
  if (!sealRefused(read.refusal))
    return (
      <span className="pg-muted">
        could not be read, so its seal was not checked: {read.refusal.error}
      </span>
    );
  return (
    <span className="pg-figure-line">
      <StatusTag status="seal-tampered" />
      <span className="pg-panel-note">refused: {read.refusal.error}</span>
    </span>
  );
}

function Records({
  base,
  config,
  label,
  going,
  query,
  status,
  run,
}: {
  readonly base: string;
  readonly config: RunConfig;
  readonly label: RunLabel | undefined;
  readonly going: boolean;
  readonly query: URLSearchParams;
  readonly status: RunStatus | null;
  readonly run: string;
}) {
  const source = runSource(config);
  const switchedOff = switchedOffWords(config);
  const ledger = useLines(`${base}/ledger`, ledgerLine);
  const gates = useLines(`${base}/gate-events`, gateEventLine);
  const events = useLines(`${base}/events`, runEvent);
  const tokens = useJson(`${base}/tokens`, tokenAccount);
  const queue = useJson(`${base}/queue`, queueListing);
  const sequence = useJson(`${base}/decisions`, decisionSequence);
  const prices = useJson("/api/prices", priceDates);
  const dates = prices.result?.ok === true ? prices.result.value : [];
  const [sheet, setSheet] = useState<string | null>(query.get("prices"));
  const chosenSheet = sheet !== null && dates.includes(sheet) ? sheet : dates.at(-1);
  const cost = useJson(
    chosenSheet === undefined ? null : `${base}/cost/${chosenSheet}`,
    costRecord,
  );
  const names =
    events.result?.ok === true ? taskNames(events.result.value) : new Map<string, string>();
  const labels =
    events.result?.ok === true ? attributionLabels(events.result.value, names) : undefined;
  const stamped =
    events.result?.ok === true
      ? events.result.value.filter((e) => !Number.isNaN(instant(e.ts)))
      : [];
  const first = stamped[0]?.ts;
  const last = stamped.at(-1)?.ts;
  const sealed =
    events.result?.ok === true
      ? events.result.value.flatMap((e) => (e.kind === "session_ended" && e.sealed ? [e] : []))
      : [];
  return (
    <div className="pg-records" data-source={sourceAttribute(source)}>
      <section className="pg-records-summary" aria-label="Run summary">
        <div className="pg-card pg-summary-card">
          <span className="pg-label">Cost{going ? " so far" : ""}</span>
          {cost.result === null ? (
            <span className="pg-muted">Reading…</span>
          ) : cost.result.ok ? (
            <Figure
              {...cost.result.value.usd}
              decimals={costDecimals(cost.result.value.usd.value)}
              source={source}
              size="lg"
              partial={going}
              atLeast={cost.result.value.lowerBound}
            />
          ) : (
            <span className="pg-muted">not read</span>
          )}
        </div>
        <div className="pg-card pg-summary-card">
          <span className="pg-label">Time{going ? " so far" : ""}</span>
          {events.result === null ? (
            <span className="pg-muted">Reading…</span>
          ) : first === undefined || last === undefined ? (
            <span className="pg-muted">not read</span>
          ) : (
            <>
              <span className="pg-summary-figure">
                {durationWords((instant(last) - instant(first)) / 1000)}
              </span>
              <span className="pg-panel-note">
                {clockTime(first).slice(0, 5)} to {clockTime(last).slice(0, 5)}
              </span>
            </>
          )}
        </div>
        <div className="pg-card pg-summary-card">
          <span className="pg-label">AI sessions{going ? " so far" : ""}</span>
          {tokens.result === null ? (
            <span className="pg-muted">Reading…</span>
          ) : tokens.result.ok ? (
            <span className="pg-summary-figure">{sessionsCounted(tokens.result.value)}</span>
          ) : (
            <span className="pg-muted">not read</span>
          )}
        </div>
      </section>

      <section className="pg-card pg-panel" aria-label="Configuration">
        <h2 className="pg-panel-title">How this run was set up</h2>
        <dl className="pg-facts">
          <dt>AI that designed</dt>
          <dd>{modelNames(config.roleModels) || "not recorded"}</dd>
          <dt>AI that reviewed</dt>
          <dd>{reviewedByWords(config)}</dd>
          {switchedOff !== null && (
            <>
              <dt>Switched off</dt>
              <dd>{switchedOff}</dd>
            </>
          )}
          <dt>
            <Term term="physics-gate">Physics gate</Term>
          </dt>
          <dd>
            <GateModeBadge mode={config.gateMode} quiet={false} />
          </dd>
        </dl>
        <details className="pg-details pg-technical">
          <summary>Technical details</summary>
          <dl className="pg-facts">
            <dt>Run</dt>
            <dd>
              {label?.label ?? `Run ${config.runId}`} <Id value={config.runId} />
            </dd>
            <dt>
              <Term term="manifest">Manifest</Term>
            </dt>
            <dd>
              <Id value={config.manifestId} short={8} name="manifest id" />
            </dd>
            <dt>Harness commit</dt>
            <dd>
              {config.harnessCommit === null ? (
                <span className="pg-muted">no commit recorded</span>
              ) : (
                <Id value={config.harnessCommit} short={8} name="harness commit" />
              )}
            </dd>
            <dt>Engine · auth</dt>
            <dd>
              <EngineWords auth={config.auth} />
            </dd>
            <dt>Builder models</dt>
            <dd className="mono">
              {Object.entries(config.roleModels)
                .map(([role, model]) => `${role}: ${model}`)
                .join(", ") || "not recorded"}
            </dd>
            <dt>Reviewer models</dt>
            <dd className="mono">
              {Object.entries(config.reviewerModels)
                .map(([role, model]) => `${role}: ${model}`)
                .join(", ") || "not recorded"}
              {reviewersOff(config) && " (pinned; no module was reviewed)"}
            </dd>
            <dt>
              Brief <Term term="digest">digest</Term>
            </dt>
            <dd>
              <Id value={config.briefSha256} short={8} name="brief digest" />
            </dd>
            <dt>
              <Term term="seed">Seed</Term>
            </dt>
            <dd className="pg-count">{config.seed}</dd>
            <dt>
              <Term term="os-layer">OS layer</Term>
            </dt>
            <dd>
              <OsLayerBadge layer={config.osLayer} quiet={false} />
            </dd>
          </dl>
          <SourceChip {...source} />
        </details>
      </section>

      <section className="pg-card pg-panel" aria-label="Cost">
        <header className="pg-panel-head">
          <h2 className="pg-panel-title">Cost{going ? " so far" : ""}</h2>
          {dates.length > 1 && (
            <span className="pg-field">
              <label className="pg-visually-hidden" htmlFor="price-sheet">
                Price sheet
              </label>
              <select
                id="price-sheet"
                value={chosenSheet}
                onChange={(e) => {
                  setSheet(e.target.value);
                }}
              >
                {dates.map((d) => (
                  <option key={d} value={d}>
                    Price sheet of {d}
                  </option>
                ))}
              </select>
            </span>
          )}
        </header>
        {cost.result === null ? (
          <LoadingState reading="the cost" rows={1} />
        ) : !cost.result.ok ? (
          <ErrorState
            title="The cost could not be read"
            {...cost.result.refusal}
            route={cost.route}
            onRetry={cost.again}
          />
        ) : (
          <>
            {going ? (
              <p className="pg-panel-note">Partial: the figures can still change.</p>
            ) : (
              cost.result.value.partial && (
                <p className="pg-panel-note">
                  Some usage was read from a stream with no result, so the figures may be short of
                  what was spent.
                </p>
              )
            )}
            <div className="pg-figure-line">
              <Figure
                {...cost.result.value.usd}
                decimals={2}
                source={source}
                size="lg"
                partial={going}
                atLeast={cost.result.value.lowerBound}
              />
              <Figure
                {...cost.result.value.nok}
                decimals={2}
                source={source}
                size="lg"
                partial={going}
                atLeast={cost.result.value.lowerBound}
              />
            </div>
            <details className="pg-details">
              <summary>
                {cost.result.value.lowerBound || cost.result.value.cutShort.length > 0
                  ? "Why at least?"
                  : "Details"}
              </summary>
              <p className="pg-panel-note">
                A <Term term="list-price">list-price estimate</Term>, at the price sheet of{" "}
                {cost.result.value.pricesDate}.
                <CostCaveat cost={cost.result.value} />
              </p>
            </details>
          </>
        )}
      </section>

      {tokens.result === null ? (
        <LoadingState reading="the token account" />
      ) : !tokens.result.ok ? (
        <ErrorState
          title="The token account could not be read"
          {...tokens.result.refusal}
          route={tokens.route}
          onRetry={tokens.again}
        />
      ) : (
        <TokensCard
          tokens={tokens.result.value}
          cost={cost.result?.ok === true ? cost.result.value : null}
          source={source}
          {...(labels === undefined ? {} : { labels })}
        />
      )}

      <section className="pg-card pg-panel" aria-label="Task ledger">
        <h2 className="pg-panel-title">Task ledger</h2>
        {ledger.result === null || events.result === null || queue.result === null ? (
          <LoadingState reading="the task ledger" />
        ) : !ledger.result.ok ? (
          <ErrorState
            title="The task ledger could not be read. Nothing of it is shown."
            {...ledger.result.refusal}
            route={ledger.route}
            onRetry={ledger.again}
          />
        ) : ledger.result.value.length === 0 ? (
          <EmptyState title="No ledger lines yet">The run has dispatched nothing.</EmptyState>
        ) : (
          <>
            {!events.result.ok && (
              <p className="pg-panel-note">
                The event log could not be read, so the plan's order, rejections, reviews with no
                verdict and escalations are not shown here.
              </p>
            )}
            {!queue.result.ok && (
              <p className="pg-panel-note">
                The approval queue could not be read, so a design task set aside does not say
                whether a person has decided it.
              </p>
            )}
            <LedgerTable
              rows={foldLedger(ledger.result.value, {
                events: events.result.ok ? events.result.value : [],
                status,
                queue: queue.result.ok ? queue.result.value : null,
                budget: config.repairBudget,
              })}
              lines={ledger.result.value.length}
              mode={config.gateMode}
              run={run}
            />
          </>
        )}
        <SourceChip {...source} />
      </section>

      <section className="pg-card pg-panel" aria-label="Trajectories">
        <h2 className="pg-panel-title">
          AI session records and their <Term term="sealed">seals</Term>
        </h2>
        {events.result === null ? (
          <LoadingState reading="the event log" />
        ) : !events.result.ok ? (
          <ErrorState
            title="The event log could not be read"
            {...events.result.refusal}
            route={events.route}
            onRetry={events.again}
          />
        ) : sealed.length === 0 ? (
          <EmptyState title="No sealed transcript">
            No session of this run ended with a captured stream.
          </EmptyState>
        ) : (
          <>
            <ul className="pg-list">
              {sealed.map((s, i) => (
                <li key={s.sessionId} className="pg-list-row">
                  <span className="pg-list-row-main">
                    <span>
                      {names.get(s.subtask) ?? "A design task"}, try {s.attempt}
                    </span>
                  </span>
                  <Seal base={base} session={s.sessionId} auto={i < FIRST_SEALS} />
                </li>
              ))}
            </ul>
            <details className="pg-details pg-technical">
              <summary>Technical details</summary>
              <dl className="pg-facts">
                {sealed.map((s) => (
                  <Fragment key={s.sessionId}>
                    <dt>
                      {names.get(s.subtask) ?? "A design task"}, try {s.attempt}
                    </dt>
                    <dd>
                      <Id value={s.sessionId} />
                    </dd>
                  </Fragment>
                ))}
              </dl>
            </details>
          </>
        )}
      </section>

      <section className="pg-card pg-panel" aria-label="Gate records">
        <h2 className="pg-panel-title">The gate's records</h2>
        {gates.result === null ? (
          <LoadingState reading="the gate's records" />
        ) : !gates.result.ok ? (
          <ErrorState
            title="The gate's records could not be read"
            {...gates.result.refusal}
            route={gates.route}
            onRetry={gates.again}
          />
        ) : gates.result.value.length === 0 ? (
          <EmptyState title="No gate records">The gate has not run in this run.</EmptyState>
        ) : (
          <>
            <Tally
              {...tallyOfChecks(gates.result.value)}
              observed={config.gateMode === "observe"}
              partial={going}
            />
            <p className="pg-panel-note">
              View: counted from {gates.result.value.length} gate records.
            </p>
            <details className="pg-details" open>
              <summary>
                {countOf(gates.result.value.length, "record")}, as the gate wrote them
              </summary>
              <div
                className="pg-table-wrap"
                role="region"
                aria-label="Gate records table"
                tabIndex={0}
              >
                <table className="pg-table" aria-label="Gate records">
                  <thead>
                    <tr>
                      <th scope="col">Check</th>
                      <th scope="col">Outcome</th>
                      <th scope="col">Value</th>
                      <th scope="col">Did a reviewer approve it?</th>
                    </tr>
                  </thead>
                  <tbody>
                    {gates.result.value.map((g, i) => (
                      <tr key={String(i)}>
                        <td title={`gate line ${String(g.seq)}`}>
                          {checkWords(g.check).name}
                          {g.node === null ? "" : ` · ${nodeLabel(g.node)}`}
                        </td>
                        <td>
                          <GateOutcome mode={g.mode} outcome={g.outcome} />
                        </td>
                        <td>
                          {g.value === null ? (
                            <span className="pg-muted">none recorded</span>
                          ) : (
                            <Quantity {...g.value} />
                          )}
                        </td>
                        <td>
                          {g.reviewerHadPassed === null
                            ? "no pass or fail recorded"
                            : `${g.reviewerHadPassed ? "yes" : "no"}, ${
                                // A try is reviewed after its gate call, the whole design before.
                                g.subtask === "integration" ? "before" : "after"
                              } the gate`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}
      </section>

      <section className="pg-card pg-panel" aria-label="Decision sequence">
        <h2 className="pg-panel-title">The run's decision sequence</h2>
        {sequence.result === null ? (
          <LoadingState reading="the decision sequence" />
        ) : !sequence.result.ok ? (
          <ErrorState
            title="The decision sequence could not be read"
            {...sequence.result.refusal}
            route={sequence.route}
            onRetry={sequence.again}
          />
        ) : (
          <details className="pg-details">
            <summary>
              {countOf(sequence.result.value.length, "step")}, in the order the run took them
            </summary>
            <ol className="pg-list">
              {sequence.result.value.map((d) => (
                <li key={d.seq} className="pg-list-row">
                  <span className="pg-list-row-main">
                    <span>
                      {d.step}
                      {d.subtask === null ? "" : ` · ${names.get(d.subtask) ?? d.subtask}`}
                      {d.attempt === null ? "" : ` · try ${String(d.attempt)}`}
                      {d.verdict === null ? "" : ` · ${d.verdict}`}
                      {d.reason === null ? "" : ` · ${d.reason}`}
                    </span>
                    <Id value={`seq ${String(d.seq)}`} copy={false} />
                  </span>
                </li>
              ))}
            </ol>
          </details>
        )}
      </section>
    </div>
  );
}

export default function RunRecords({ setHeader, query }: ViewProps) {
  const chosen = useChosenRun(query);
  const { runs, config, status, base, label } = chosen;
  const configValue = config?.ok === true ? config.value : undefined;
  const phase = phaseOfResult(status);
  const going = phase === "going";
  useEffect(() => {
    if (runs?.ok === true && runs.value.length === 0)
      setHeader({ title: "Run records", runState: "none" });
    else if (config?.ok === false || runs?.ok === false)
      setHeader({ title: "Run records", runState: "unread" });
    else if (configValue !== undefined)
      setHeader({
        title: "Run records",
        source: runSource(configValue),
        gateMode: configValue.gateMode,
        osLayer: configValue.osLayer,
        inProgress: going,
        phase,
        standing: chosen.standing,
        ...(label === undefined ? {} : { run: label }),
      });
  }, [runs, config, configValue, going, phase, chosen.standing, label, setHeader]);
  if (runs === null) return <LoadingState reading="the run list" />;
  if (!runs.ok)
    return (
      <ErrorState title="The run list could not be read" {...runs.refusal} route="/api/runs" />
    );
  if (chosen.chosen === undefined || base === null)
    return (
      <EmptyState title="No run to show yet">
        A run's records appear here once a run is recorded on this machine.
      </EmptyState>
    );
  return (
    <div className="pg-screen">
      <RunSwitcher
        runs={runs.value}
        chosen={chosen.chosen}
        labels={chosen.labels}
        area={AREA}
        slug={SLUG}
        allShown={chosen.allShown}
        showAll={chosen.showAll}
      />
      {config === null ? (
        <LoadingState reading="the run's configuration" />
      ) : !config.ok ? (
        <ErrorState
          title="The run's configuration could not be read"
          {...config.refusal}
          onRetry={chosen.again}
        />
      ) : (
        <Records
          key={base}
          base={base}
          config={config.value}
          label={label}
          going={going}
          query={query}
          status={status?.ok === true ? status.value : null}
          run={runKey(chosen.chosen)}
        />
      )}
    </div>
  );
}
