/**
 * The gate's per-check records for one run, in its mode, read first as pictures: one line of
 * figures (what passed on a real value, what failed, what the gate could not judge), one card per
 * kind of check, then the table of what failed or warned, with every record one filter away. How
 * the gate counted, and where the records come from, are in folds at the foot. The gate's check of
 * the values stated for the parts is a group of its own below, which no figure counts. Beside it, the
 * same brief run with the gate in another mode, when the person picks one. A run whose gate was
 * off says so and shows no result.
 */
import { useEffect, useState } from "react";

import { runEvent } from "../../api/events";
import { type CheckName as CheckKind, gateCheck } from "../../api/run";
import { Segmented } from "../../design/components/actions/Segmented";
import { Id } from "../../design/components/data/Id";
import { SourceChip } from "../../design/components/data/SourceChip";
import { sourceAttribute } from "../../design/components/data/source";
import { Term } from "../../design/components/help/Term";
import { Icon } from "../../design/components/icons/Icon";
import { InProgressBadge } from "../../design/components/status/InProgressBadge";
import { EmptyState, ErrorState, LoadingState } from "../../design/components/status/States";
import { GateModeBadge } from "../../design/components/verdict/GateMode";
import { Tally } from "../../design/components/verdict/Tally";
import { tallyOfChecks } from "../../design/tally";
import type { ViewProps } from "../../shell/header";
import { hrefFor } from "../../shell/route";
import { checkWords, RELEASE_GROUP } from "../../words/checks";
import { reviewersOff } from "../../words/runSettings";
import { useConfigs } from "../common/configs";
import { useLines } from "../common/read";
import { subtaskNames } from "../common/rows";
import { RunSwitcher } from "../common/RunSwitcher";
import { phaseOfResult, runKey, runSource, useChosenRun } from "../common/runs";
import {
  CheckCards,
  CheckHeadline,
  ChecksTable,
  CountsExplained,
  type Filter,
  headlineOf,
  kept,
  ReleaseChecks,
} from "./ChecksTable";
import "./gate-checks.css";
import { PairedRun } from "./PairedRun";
import { pairable } from "./pairing";

const AREA = "orchestration";
const SLUG = "gate-checks";

export default function GateChecks({ setHeader, query }: ViewProps) {
  const chosen = useChosenRun(query);
  const { runs, config, status, base, label } = chosen;
  const checks = useLines(base === null ? null : `${base}/gate-checks`, gateCheck);
  const release = useLines(base === null ? null : `${base}/release-checks`, gateCheck);
  const events = useLines(base === null ? null : `${base}/events`, runEvent);
  const configs = useConfigs(runs?.ok === true ? runs.value : null);
  const [filter, setFilter] = useState<Filter>("problems");
  const [pressed, setKind] = useState<CheckKind | null>(null);
  const configValue = config?.ok === true ? config.value : undefined;
  const phase = phaseOfResult(status);
  const going = phase === "going";
  useEffect(() => {
    if (runs?.ok === true && runs.value.length === 0)
      setHeader({ title: "Gate checks", runState: "none" });
    else if (config?.ok === false || runs?.ok === false || checks.result?.ok === false)
      setHeader({ title: "Gate checks", runState: "unread" });
    else if (configValue !== undefined)
      setHeader({
        title: "Gate checks",
        source: runSource(configValue),
        gateMode: configValue.gateMode,
        osLayer: configValue.osLayer,
        inProgress: going,
        phase,
        standing: chosen.standing,
        ...(label === undefined ? {} : { run: label }),
      });
  }, [runs, config, configValue, going, phase, chosen.standing, label, setHeader, checks.result]);
  if (runs === null) return <LoadingState reading="the run list" />;
  if (!runs.ok)
    return (
      <ErrorState title="The run list could not be read" {...runs.refusal} route="/api/runs" />
    );
  if (chosen.chosen === undefined || base === null)
    return (
      <EmptyState title="No run to show yet">
        A run's gate checks appear here once a run is recorded on this machine.
      </EmptyState>
    );
  const pairHref = (key: string | null) => {
    const next = new URLSearchParams(query);
    if (chosen.chosen !== undefined) next.set("run", runKey(chosen.chosen));
    if (key === null) next.delete("pair");
    else next.set("pair", key);
    return hrefFor(AREA, SLUG, next);
  };
  const switcher = (
    <RunSwitcher
      runs={runs.value}
      chosen={chosen.chosen}
      labels={chosen.labels}
      area={AREA}
      slug={SLUG}
      allShown={chosen.allShown}
      showAll={chosen.showAll}
    />
  );
  if (config === null || checks.result === null || release.result === null)
    return (
      <div className="pg-screen">
        {switcher}
        <LoadingState reading="the gate's records" />
      </div>
    );
  if (!config.ok)
    return (
      <div className="pg-screen">
        {switcher}
        <ErrorState
          title="The run's configuration could not be read"
          {...config.refusal}
          onRetry={chosen.again}
        />
      </div>
    );
  if (!checks.result.ok)
    return (
      <div className="pg-screen">
        {switcher}
        <ErrorState
          title="The gate checks could not be read. Nothing is shown rather than a partial list."
          {...checks.result.refusal}
          route={checks.route}
          onRetry={checks.again}
        />
      </div>
    );
  const cfg = config.value;
  const source = runSource(cfg);
  const all = checks.result.value;
  const released = release.result.ok ? release.result.value : [];
  const names =
    events.result?.ok === true ? subtaskNames(events.result.value) : new Map<string, string>();
  // A kind pressed on another run that this one has no record of would hide every check here.
  const kind = all.some((c) => c.name === pressed) ? pressed : null;
  const shown = kept(all, filter, kind);
  const observed = cfg.gateMode === "observe";
  const counts = headlineOf(all);
  const nothingFailed = counts.failed + counts.warned === 0;
  return (
    <div className="pg-screen">
      {switcher}
      <div className="pg-split">
        <section
          className="pg-card pg-panel"
          aria-label="Gate checks"
          data-source={sourceAttribute(source)}
        >
          <header className="pg-panel-head">
            <h2 className="pg-panel-title">
              <Term term="physics-gate">Physics gate</Term> checks
            </h2>
            <GateModeBadge mode={cfg.gateMode} />
            {going && <InProgressBadge />}
          </header>
          {cfg.gateMode !== "off" && (
            <p className="pg-panel-note">
              {observed
                ? "These automatic physics checks looked at every design and stopped none: the gate was observing."
                : reviewersOff(cfg)
                  ? "Every design passes these automatic physics checks before it is accepted."
                  : "Every design passes these automatic physics checks before a reviewer reads it."}
            </p>
          )}
          {cfg.gateMode === "off" ? (
            <EmptyState title="The gate did not run">
              This run's gate mode is off: every gate stage was skipped and recorded as skipped. No
              check result exists, so none is shown.
            </EmptyState>
          ) : all.length === 0 ? (
            <EmptyState title="No gate checks recorded">
              {released.length === 0 ? "The gate has not run in this run." : RELEASE_GROUP.onlyThis}
            </EmptyState>
          ) : (
            <>
              <CheckHeadline checks={all} observed={observed} partial={going} />
              <CheckCards checks={all} observed={observed} chosen={kind} onChoose={setKind} />
              <div className="pg-toolbar">
                <span className="pg-toolbar-label">
                  {kind === null ? "Every kind of check" : checkWords(kind).name}
                </span>
                <span className="pg-toolbar-end">
                  <Segmented
                    label="Show checks"
                    value={filter}
                    onChange={setFilter}
                    options={[
                      { value: "problems", label: "Problems" },
                      { value: "unchecked", label: "Not checked" },
                      { value: "all", label: "All" },
                    ]}
                  />
                </span>
              </div>
              {shown.length > 0 ? (
                <ChecksTable checks={shown} names={names} />
              ) : filter === "problems" && nothingFailed ? (
                <p className="pg-check-clear">
                  <Icon name="check" />
                  {observed
                    ? "Nothing would have failed. The gate was observing, so nothing was stopped."
                    : "Nothing failed. Choose All to see every check."}
                </p>
              ) : (
                <p className="pg-panel-empty">No check matches this filter.</p>
              )}
              <details className="pg-details">
                <summary>How the gate counted</summary>
                <Tally {...tallyOfChecks(all)} observed={observed} partial={going} />
                <p className="pg-panel-note">
                  Counted from {all.length} gate records, one per check and scope that passed and
                  one per failing, warning or <Term term="unchecked">unchecked</Term> instance.
                  Records alike in one gate call share a row, with their count.
                </p>
                <CountsExplained
                  unchecked={tallyOfChecks(all).unchecked}
                  overNothing={tallyOfChecks(all).overNothing ?? 0}
                />
              </details>
            </>
          )}
          {release.result.ok ? (
            <ReleaseChecks checks={released} />
          ) : (
            <ErrorState
              title={RELEASE_GROUP.unread}
              {...release.result.refusal}
              route={release.route}
              onRetry={release.again}
            />
          )}
          <details className="pg-details pg-technical">
            <summary>Technical details</summary>
            <p className="pg-panel-note pg-figure-line">
              Read from the gate's records of {label?.label ?? `Run ${chosen.chosen.name}`},
              manifest <Id value={cfg.manifestId.slice(0, 12)} copy={false} />
              <SourceChip {...source} />
            </p>
          </details>
        </section>
        {configs === null ? (
          <LoadingState reading="the other runs' configurations" />
        ) : configs.ok ? (
          <PairedRun
            chosen={cfg}
            candidates={pairable(cfg, configs.value)}
            labels={chosen.labels}
            pairKey={query.get("pair")}
            pairHref={pairHref}
          />
        ) : (
          <ErrorState title="The other runs could not be read" {...configs.refusal} />
        )}
      </div>
    </div>
  );
}
