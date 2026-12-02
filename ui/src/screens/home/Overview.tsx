/**
 * The run overview, read in five seconds: what the run is and how it ended, the robot in 3D where
 * this build has it, the headline figures, how the design areas connect, what the run made, and
 * one key result. Each panel reads its own routes and stands alone: one that cannot be read says
 * so in its place and the others are drawn. Every figure links to the screen that shows it whole.
 */
import type { ComponentType, ReactNode } from "react";
import { useMemo } from "react";

import { designFilesRoute, type ListedModule, modulesListing } from "../../api/designFiles";
import { drawingsListing, drawingsRoute, type ListedDrawing } from "../../api/drawings";
import { costRecord, ledgerLine, priceDates } from "../../api/records";
import { gateCheck } from "../../api/run";
import { graphAt } from "../../api/graph";
import {
  type AttemptRecords,
  attemptRecords,
  attemptRoute,
  seriesListing,
  seriesRoute,
} from "../../api/series";
import type { Result as Read } from "../../api/client";
import { Icon } from "../../design/components/icons/Icon";
import { recordAddress } from "../common/addresses";
import { Card } from "../../design/components/layout/Card";
import { StatCard } from "../../design/components/layout/StatCard";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import { hrefFor } from "../../shell/route";
import { quantityLabel } from "../../words/humanise";
import type { RunLabel } from "../../words/runs";
import { useJson, useLines } from "../common/read";
import { runBase, runKey } from "../common/runs";
import { AreaMap } from "./AreaMap";
import type { RunRead } from "./data";
import { KeyResult, withDegrees } from "./KeyResult";
import { MadeFiles } from "./MadeFiles";
import {
  type AreaMap as AreaMapData,
  areaMap,
  checkCounts,
  completingRole,
  fallsOf,
  type KeyAttempt,
  keyAttempt,
  partCounts,
  spanOf,
  stopAngle,
  workOf,
} from "./glance";
import { DownloadBase, DownloadEverything, RobotIn3D } from "./slots";
import { strip } from "./strip";
import { dollarsWords, durationWords, OVERVIEW_COPY } from "./words";

const Robot: ComponentType<{ readonly base: string }> | null = RobotIn3D;
const Base: ComponentType<{ readonly base: string; readonly children: ReactNode }> | null =
  DownloadBase;
const All: ComponentType<{ readonly base: string }> | null = DownloadEverything;

function screen(area: string, slug: string, run: string, more: Record<string, string> = {}) {
  return hrefFor(area, slug, new URLSearchParams({ run, ...more }));
}

/** The headline figures: parts, checks, work, cost and time. */
function Figures({ read }: { readonly read: RunRead }) {
  const base = runBase(read.run);
  const key = runKey(read.run);
  const ledger = useLines(`${base}/ledger`, ledgerLine);
  const checks = useLines(`${base}/gate-checks`, gateCheck);
  const prices = useJson("/api/prices", priceDates);
  const newest = prices.result?.ok === true ? prices.result.value.at(-1) : undefined;
  const cost = useJson(newest === undefined ? null : `${base}/cost/${newest}`, costRecord);
  const events = read.events.ok ? read.events.value : [];
  const parts = partCounts(events);
  const gateMode = read.config.ok ? read.config.value.gateMode : null;
  const counted = checks.result?.ok === true ? checkCounts(checks.result.value) : null;
  // Under observe the gate stopped nothing: its outcomes are what it would have done.
  const observed = gateMode === "observe";
  const work = ledger.result?.ok === true ? workOf(ledger.result.value) : null;
  const span = spanOf(events);
  const queue = screen("collaboration", "approval-queue", key);
  const gate = screen("orchestration", "gate-checks", key);
  const timeline = screen("orchestration", "run-timeline", key);
  const records = screen("home", "run-records", key);
  return (
    <div className="pg-stats" aria-label="The run in figures" role="group">
      {parts !== null && (
        <>
          <StatCard icon="package" figure={parts.total} label={OVERVIEW_COPY.parts} href={queue} />
          <StatCard icon="hammer" figure={parts.make} label={OVERVIEW_COPY.toMake} href={queue} />
          <StatCard
            icon="package-check"
            figure={parts.buy}
            label={OVERVIEW_COPY.toBuy}
            href={queue}
          />
          {parts.have > 0 && (
            <StatCard icon="check" figure={parts.have} label={OVERVIEW_COPY.toHave} href={queue} />
          )}
        </>
      )}
      {gateMode === "off" ? (
        <StatCard
          icon="shield-off"
          figure="Off"
          label={OVERVIEW_COPY.gateOff}
          tone="warn"
          href={gate}
        />
      ) : counted === null ? (
        checks.result?.ok === false ? (
          <StatCard icon="shield-check" figure="?" label="checks could not be read" href={gate} />
        ) : null
      ) : (
        <>
          <StatCard
            icon="shield-check"
            figure={counted.passed}
            label={observed ? OVERVIEW_COPY.wouldPass : OVERVIEW_COPY.passed}
            tone={observed ? "quiet" : "pass"}
            title={observed ? OVERVIEW_COPY.observedTip : OVERVIEW_COPY.passedTip}
            href={gate}
          />
          <StatCard
            icon="octagon-x"
            figure={counted.failed}
            label={observed ? OVERVIEW_COPY.wouldFail : OVERVIEW_COPY.failed}
            tone={counted.failed > 0 ? (observed ? "warn" : "fail") : "quiet"}
            {...(observed ? { title: OVERVIEW_COPY.observedTip } : {})}
            href={gate}
          />
          {counted.warned > 0 && (
            <StatCard
              icon="octagon-x"
              figure={counted.warned}
              label={OVERVIEW_COPY.warned}
              tone="warn"
              href={gate}
            />
          )}
          <StatCard
            icon="minus"
            figure={counted.notChecked}
            label={OVERVIEW_COPY.notChecked}
            tone="quiet"
            title={OVERVIEW_COPY.notCheckedTip}
            href={gate}
          />
        </>
      )}
      {work !== null && (
        <>
          <StatCard
            icon="list-checks"
            figure={work.tasks}
            label={OVERVIEW_COPY.tasks}
            href={timeline}
          />
          <StatCard
            icon="rotate-cw"
            figure={work.tries}
            label={OVERVIEW_COPY.tries}
            href={timeline}
          />
        </>
      )}
      {cost.result?.ok === true && (
        <StatCard
          icon="wallet"
          figure={dollarsWords(Number(cost.result.value.usd.value), cost.result.value.lowerBound)}
          label={
            cost.result.value.lowerBound
              ? `${OVERVIEW_COPY.costAtLeast} · ${OVERVIEW_COPY.cost}`
              : OVERVIEW_COPY.cost
          }
          {...(cost.result.value.lowerBound ? { title: OVERVIEW_COPY.costTip } : {})}
          href={records}
        />
      )}
      {span !== null && (
        <StatCard
          icon="clock"
          figure={durationWords(span)}
          label={OVERVIEW_COPY.time}
          href={timeline}
        />
      )}
    </div>
  );
}

/** The design areas as a block diagram, with the part or circuit each made under its name. */
/** The run's design areas, from its log, its ledger and its status; ``null`` until all are read. */
function useAreas(read: RunRead) {
  const ledger = useLines(`${runBase(read.run)}/ledger`, ledgerLine);
  const map = useMemo(() => {
    if (!read.events.ok || !read.status.ok || ledger.result?.ok !== true) return null;
    return areaMap(
      read.events.value,
      strip(ledger.result.value, read.events.value, read.status.value),
      read.status.value.completion.modules,
    );
  }, [read.events, read.status, ledger.result]);
  return { ledger, map };
}

function Areas({
  read,
  ledger,
  map,
}: {
  readonly read: RunRead;
  readonly ledger: ReturnType<typeof useAreas>["ledger"];
  readonly map: AreaMapData | null;
}) {
  const base = runBase(read.run);
  const key = runKey(read.run);
  const files = useJson(designFilesRoute(base), modulesListing);
  if (ledger.result === null) return <LoadingState reading="the design areas" rows={2} />;
  if (!ledger.result.ok)
    return (
      <ErrorState
        title="The design areas could not be read"
        {...ledger.result.refusal}
        route={ledger.route}
        onRetry={ledger.again}
      />
    );
  if (map === null || map.areas.length === 0)
    return <p className="pg-panel-empty">The run planned no design area yet.</p>;
  const details = new Map<string, string>();
  if (files.result?.ok === true)
    for (const row of files.result.value)
      if (row.kind === "read") {
        const made = [...row.parts, ...row.circuits].map(quantityLabel).join(", ");
        if (made !== "") details.set(row.role, made);
      }
  return (
    <AreaMap
      map={map}
      details={details}
      hrefOf={(role) => {
        const module =
          files.result?.ok === true
            ? files.result.value.find((r) => r.kind === "read" && r.role === role)
            : undefined;
        return module?.kind === "read"
          ? screen("orchestration", "design-files", key, { module: module.subtask })
          : screen("orchestration", "run-timeline", key);
      }}
    />
  );
}

function Made({ read }: { readonly read: RunRead }) {
  const base = runBase(read.run);
  const key = runKey(read.run);
  const files = useJson(designFilesRoute(base), modulesListing);
  const drawings = useJson(drawingsRoute(base), drawingsListing);
  if (files.result === null || drawings.result === null)
    return <LoadingState reading="the files the run made" rows={2} />;
  const modules: ListedModule[] = files.result.ok
    ? files.result.value.flatMap((r) => (r.kind === "read" ? [r] : []))
    : [];
  const sheets: ListedDrawing[] = drawings.result.ok
    ? drawings.result.value.flatMap((r) => (r.kind === "read" ? [r] : []))
    : [];
  const tiles = <MadeFiles base={base} runKey={key} drawings={sheets} modules={modules} />;
  return (
    <>
      {modules.length === 0 && sheets.length === 0 && (
        <p className="pg-panel-empty">{OVERVIEW_COPY.noFiles}</p>
      )}
      {Base === null ? tiles : <Base base={base}>{tiles}</Base>}
    </>
  );
}

/** What the whole robot's check reads: the completing area's merged attempt, its records, and
 * the stop angle the design graph records. Read once, for the banner and the key result. */
function useWholeRobot(read: RunRead) {
  const base = runBase(read.run);
  const listing = useJson(seriesRoute(base), seriesListing);
  const graph = useJson(`${base}/graph`, graphAt);
  const at =
    listing.result?.ok === true
      ? keyAttempt(listing.result.value, read.events.ok ? completingRole(read.events.value) : null)
      : null;
  const records = useJson(
    at === null ? null : attemptRoute(base, at.subtask, at.attempt),
    attemptRecords,
  );
  const stop = graph.result?.ok === true ? stopAngle(graph.result.value.nodes) : null;
  return { listing, at, records, stop };
}

/**
 * The whole robot's check, said first: how many of the built design's simulations fall over
 * (their tilt passes the stop angle), and how many design areas are built but not declared
 * complete. Nothing until both are read; nothing when the run records no tilt to judge.
 */
function WholeRobot({
  runKey: key,
  at,
  records,
  stop,
  map,
}: {
  readonly runKey: string;
  readonly at: KeyAttempt | null;
  readonly records: Read<AttemptRecords> | null;
  readonly stop: number | null;
  readonly map: AreaMapData | null;
}) {
  if (at === null || stop === null || records?.ok !== true) return null;
  const falls = fallsOf(records.value, stop);
  if (falls === null) return null;
  const open = map?.areas.filter((a) => a.state === "built-not-declared").length ?? 0;
  const fails = falls.falls > 0;
  const what = falls.pushed ? "pushes" : "simulations";
  return (
    <a
      className={
        fails ? "pg-robot-check pg-robot-check-fail" : "pg-robot-check pg-robot-check-pass"
      }
      href={recordAddress(key, at.subtask, at.attempt, falls.first)}
    >
      <Icon name={fails ? "octagon-x" : "badge-check"} size={22} />
      <span className="pg-robot-check-head">
        {fails
          ? `${OVERVIEW_COPY.robotCheck}: falls over in ${String(falls.falls)} of ${String(falls.of)} ${what}`
          : `${OVERVIEW_COPY.robotCheck}: recovers in all ${String(falls.of)} ${what}`}
      </span>
      <span className="pg-robot-check-sub">
        {fails
          ? `The tilt of the built design passes its stop angle, ${withDegrees(stop, "rad")}.`
          : `The tilt of the built design stays inside its stop angle, ${withDegrees(stop, "rad")}.`}
        {open > 0 &&
          ` ${String(open)} design ${open === 1 ? "area is" : "areas are"} built but not declared complete.`}
      </span>
      <span className="pg-robot-check-open">{OVERVIEW_COPY.openSimulation} →</span>
    </a>
  );
}

function Result({
  read,
  robot,
}: {
  readonly read: RunRead;
  readonly robot: ReturnType<typeof useWholeRobot>;
}) {
  const base = runBase(read.run);
  const { listing, at, records, stop } = robot;
  if (listing.result === null) return <LoadingState reading="the simulations" rows={2} />;
  if (!listing.result.ok)
    return (
      <ErrorState
        title="The simulations could not be read"
        {...listing.result.refusal}
        route={listing.route}
        onRetry={listing.again}
      />
    );
  if (at === null) return <p className="pg-panel-empty">{OVERVIEW_COPY.noResult}</p>;
  if (records.result === null) return <LoadingState reading="the simulations" rows={2} />;
  if (!records.result.ok)
    return (
      <ErrorState
        title="The simulations could not be read"
        {...records.result.refusal}
        route={records.route}
        onRetry={records.again}
      />
    );
  return (
    <KeyResult
      base={base}
      runKey={runKey(read.run)}
      at={at}
      records={records.result.value}
      stop={stop}
    />
  );
}

export function Overview({
  read,
  label,
  standing,
}: {
  readonly read: RunRead;
  readonly label: RunLabel | undefined;
  /** Where the run stands, as Home words it. */
  readonly standing: ReactNode;
}) {
  const base = runBase(read.run);
  const key = runKey(read.run);
  const waiting = read.queue.ok ? read.queue.value.open.length : 0;
  const areas = useAreas(read);
  const robot = useWholeRobot(read);
  return (
    <section className="pg-overview" aria-label={OVERVIEW_COPY.title}>
      <header className="pg-overview-head">
        <h2 className="pg-overview-title" title={label?.detail}>
          {label?.label ?? `Run ${read.run.name}`}
        </h2>
        <div className="pg-overview-standing">{standing}</div>
        {waiting > 0 && (
          <a
            className="pg-btn pg-btn-act pg-overview-waiting"
            href={screen("collaboration", "approval-queue", key)}
          >
            {waiting} {OVERVIEW_COPY.waitingFor} →
          </a>
        )}
      </header>
      <WholeRobot
        runKey={key}
        at={robot.at}
        records={robot.records.result}
        stop={robot.stop}
        map={areas.map}
      />
      <div className={Robot === null ? "pg-overview-top" : "pg-overview-top pg-overview-top-hero"}>
        {Robot !== null && (
          <div className="pg-overview-hero">
            <Robot base={base} />
          </div>
        )}
        <Figures read={read} />
      </div>
      <Card title={OVERVIEW_COPY.mapTitle} lead={OVERVIEW_COPY.mapLead}>
        <Areas read={read} ledger={areas.ledger} map={areas.map} />
      </Card>
      <Card
        title={OVERVIEW_COPY.madeTitle}
        lead={OVERVIEW_COPY.madeLead}
        {...(All === null ? {} : { aside: <All base={base} /> })}
      >
        <Made read={read} />
      </Card>
      <Card title={OVERVIEW_COPY.resultTitle}>
        <Result read={read} robot={robot} />
      </Card>
    </section>
  );
}
