/**
 * One part's 3D view, for the Drawings screen: shown beside the part's sheet.
 *
 * Read from the run's models route: the model of this part, when the converter made one and the
 * server serves it; why not, when it does not; and that there is none yet, when there is none.
 * Nothing here is measured or decided: the sheet holds the dimensions.
 */
import "./models3d.css";

import { modelFileRoute, modelsListing, modelsRoute, type ModelRow } from "../api/models";
import { StateBanner } from "../design/components/status/StateBanner";
import { ErrorState, LoadingState } from "../design/components/status/States";
import { useJson } from "../screens/common/read";
import type { EngineLoader } from "./engine";
import { ModelViewer } from "./ModelViewer";
import { partWords } from "./partNames";
import { MODEL_COPY } from "./words";

/** The rows of ``part``: the served one first, by file name, then any that were refused. */
export function rowsOf(rows: readonly ModelRow[], part: string): readonly ModelRow[] {
  const mine = rows.filter((row) => row.kind !== "unread" && row.part === part);
  return [...mine.filter((r) => r.kind === "served"), ...mine.filter((r) => r.kind !== "served")];
}

export function PartModel({
  base,
  part,
  engine,
}: {
  readonly base: string;
  readonly part: string;
  readonly engine?: EngineLoader;
}) {
  const listing = useJson(modelsRoute(base), modelsListing);
  let body;
  if (listing.result === null) body = <LoadingState reading={MODEL_COPY.reading} rows={1} />;
  else if (!listing.result.ok)
    body = (
      <ErrorState
        title={MODEL_COPY.listError}
        {...listing.result.refusal}
        route={listing.route}
        onRetry={listing.again}
      />
    );
  else {
    const [first] = rowsOf(listing.result.value, part);
    if (first === undefined)
      body = <p className="pg-panel-empty">{`${MODEL_COPY.noneTitle}. ${MODEL_COPY.noneBody}`}</p>;
    else if (first.kind === "served")
      body = (
        <ModelViewer
          key={modelFileRoute(base, part, first.facts.glbFile)}
          url={modelFileRoute(base, part, first.facts.glbFile)}
          label={MODEL_COPY.viewOf(partWords(part))}
          tag={MODEL_COPY.designed}
          caption={MODEL_COPY.partCaption(partWords(part))}
          facts={first.facts}
          {...(engine === undefined ? {} : { engine })}
        />
      );
    else if (first.kind === "refused")
      body = (
        <StateBanner kind="error" title={MODEL_COPY.refusedTitle}>
          {first.reason}
        </StateBanner>
      );
  }
  return (
    <section className="pg-card pg-panel pg-model-panel" aria-label={MODEL_COPY.viewTitle}>
      <header className="pg-panel-head">
        <h3 className="pg-panel-title">{MODEL_COPY.viewTitle}</h3>
      </header>
      {body}
    </section>
  );
}
