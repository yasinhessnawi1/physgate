/**
 * The Design files screen: a run's build guide first, where it has one, and all its files second.
 *
 * With no guide the screen is the files alone, as they always were, under one line that says so.
 * A guide that did not pass its checks is not shown; its reasons are, and the files stay one tab
 * away. An address that names a module opens the files, as links from other screens do.
 */
import { useEffect } from "react";

import { buildGuideRoute, guideAnswer } from "../../api/buildGuide";
import { TabPanel, Tabs } from "../../design/components/actions/Tabs";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import type { EngineLoader } from "../../guide3d/engine";
import type { ViewProps } from "../../shell/header";
import { hrefFor } from "../../shell/route";
import { useJson } from "../common/read";
import { RunSwitcher } from "../common/RunSwitcher";
import { phaseOfResult, runKey, runSource, useChosenRun } from "../common/runs";
import DesignFiles from "./DesignFiles";
import { BuildGuide } from "./guide/BuildGuide";
import { GUIDE_COPY as COPY } from "./guide/words";
import { DESIGN_FILES_COPY } from "./words";

const AREA = "orchestration";
const SLUG = "design-files";
type Tab = "guide" | "files";

export default function DesignScreen({
  setHeader,
  query,
  engine,
}: ViewProps & { readonly engine?: EngineLoader }) {
  const chosen = useChosenRun(query);
  const { runs, config, status, base, label } = chosen;
  const answer = useJson(base === null ? null : buildGuideRoute(base), guideAnswer);
  const found = answer.result;
  const none = found?.ok === true && found.value.state === "none";
  const asked = query.get("tab");
  const tab: Tab =
    asked === "files" || (asked === null && query.get("module") !== null) ? "files" : "guide";
  const guiding = !none && tab === "guide" && base !== null;
  const configValue = config?.ok === true ? config.value : undefined;
  const phase = phaseOfResult(status);
  // The files' own screen names itself in the top bar; the guide does the same for its run.
  useEffect(() => {
    if (!guiding || configValue === undefined) return;
    setHeader({
      title: DESIGN_FILES_COPY.title,
      source: runSource(configValue),
      gateMode: configValue.gateMode,
      osLayer: configValue.osLayer,
      inProgress: phase === "going",
      phase,
      standing: chosen.standing,
      ...(label === undefined ? {} : { run: label }),
    });
  }, [guiding, configValue, phase, chosen.standing, label, setHeader]);

  const files = <DesignFiles setHeader={setHeader} query={query} />;
  if (base === null || chosen.chosen === undefined || runs?.ok !== true) return files;
  if (found === null)
    return (
      <div className="pg-screen">
        <LoadingState reading={DESIGN_FILES_COPY.readingRun} />
      </div>
    );
  if (none)
    return (
      <>
        <p className="pg-screen-lead pg-guide-none">{COPY.none}</p>
        {files}
      </>
    );
  const run = runKey(chosen.chosen);
  return (
    <div className="pg-screen">
      <Tabs<Tab>
        label={COPY.tabs}
        idBase="design-files"
        value={tab}
        tabs={[
          { value: "guide", label: COPY.tab, icon: "hammer" },
          { value: "files", label: COPY.filesTab, icon: "package" },
        ]}
        onChange={(next) => {
          window.location.hash = hrefFor(AREA, SLUG, new URLSearchParams({ run, tab: next })).slice(
            1,
          );
        }}
      />
      <TabPanel idBase="design-files" value={tab}>
        {tab === "files" ? (
          files
        ) : (
          <>
            <RunSwitcher
              runs={runs.value}
              chosen={chosen.chosen}
              labels={chosen.labels}
              area={AREA}
              slug={SLUG}
              allShown={chosen.allShown}
              showAll={chosen.showAll}
            />
            {!found.ok ? (
              <ErrorState
                title={COPY.errorTitle}
                {...found.refusal}
                route={answer.route}
                onRetry={answer.again}
              />
            ) : found.value.state === "shown" ? (
              <BuildGuide
                guide={found.value.guide}
                base={base}
                run={run}
                area={AREA}
                slug={SLUG}
                query={query}
                {...(engine === undefined ? {} : { engine })}
              />
            ) : found.value.state === "refused" ? (
              <section className="pg-card pg-panel" aria-label={COPY.refusedTitle}>
                <h2 className="pg-panel-title">{COPY.refusedTitle}</h2>
                <p>{COPY.refusedBody}</p>
                <ul>
                  {found.value.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </section>
            ) : null}
          </>
        )}
      </TabPanel>
    </div>
  );
}
