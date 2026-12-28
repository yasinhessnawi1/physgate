/**
 * "The robot in 3D", for Home: the kit as its maker models it, and beside it each part the run
 * designed.
 *
 * The run's parts are shown beside the kit, never placed on it: the run did not choose where a
 * part is mounted, so a placement here would be one nobody made. Each view says whose it is:
 * "Kit, as Pololu models it" over the maker's model, "Designed by this run" over the run's part.
 * When the server was started with no kit model, the panel shows the run's parts alone and says
 * so. A view the server did not serve is listed with its reason. One part is drawn at a time, chosen from the run's parts, so the page holds two drawings at
 * most.
 */
import "./models3d.css";

import { useState } from "react";

import {
  KIT_ROUTE,
  type KitModel,
  kitModel,
  modelFileRoute,
  modelsListing,
  modelsRoute,
  type ServedModel,
} from "../api/models";
import { EmptyState, ErrorState, LoadingState } from "../design/components/status/States";
import { type Read, useJson } from "../screens/common/read";
import type { EngineLoader } from "./engine";
import { ModelViewer } from "./ModelViewer";
import { partWords } from "./partNames";
import { isPololu, MODEL_COPY } from "./words";

function Kit({
  kit,
  engine,
}: {
  readonly kit: Read<KitModel>;
  readonly engine: EngineLoader | undefined;
}) {
  if (kit.result === null) return <LoadingState reading="the kit's model" rows={1} />;
  if (!kit.result.ok) {
    // No kit model named at start: the panel shows the run's parts alone.
    if (kit.result.refusal.status === 404) return null;
    return <ErrorState title={MODEL_COPY.kitError} {...kit.result.refusal} route={kit.route} />;
  }
  const { route, facts } = kit.result.value;
  const tag =
    facts.source !== null && isPololu(facts.source.url)
      ? MODEL_COPY.kitAsPololu
      : MODEL_COPY.kitAsMaker;
  return (
    <div className="pg-robot-side" data-side="kit">
      <ModelViewer
        key={route}
        url={route}
        label={tag}
        tag={tag}
        caption={MODEL_COPY.kitCaption}
        facts={facts}
        {...(facts.source === null
          ? {}
          : {
              more: (
                <p className="pg-panel-note">
                  {facts.source.title}. {MODEL_COPY.publishedAt}{" "}
                  <span className="mono">{facts.source.url}</span>
                </p>
              ),
            })}
        {...(engine === undefined ? {} : { engine })}
      />
    </div>
  );
}

function Designed({
  base,
  engine,
}: {
  readonly base: string;
  readonly engine: EngineLoader | undefined;
}) {
  const listing = useJson(modelsRoute(base), modelsListing);
  const [chosen, setChosen] = useState<string | null>(null);
  if (listing.result === null) return <LoadingState reading="the run's 3D views" rows={1} />;
  if (!listing.result.ok)
    return (
      <ErrorState
        title={MODEL_COPY.listError}
        {...listing.result.refusal}
        route={listing.route}
        onRetry={listing.again}
      />
    );
  const served = listing.result.value.filter((row): row is ServedModel => row.kind === "served");
  const notServed = listing.result.value.filter((row) => row.kind !== "served");
  const refused = notServed.length > 0 && (
    <div role="note">
      <p className="pg-panel-note">{MODEL_COPY.refusedSome(notServed.length)}</p>
      <ul className="pg-list">
        {notServed.map((row, i) => (
          <li key={String(i)}>
            {row.kind === "refused"
              ? `${partWords(row.part)}: ${row.reason}`
              : `${MODEL_COPY.unreadRow}: ${row.error}`}
          </li>
        ))}
      </ul>
    </div>
  );
  if (served.length === 0 && refused !== false)
    return (
      <div className="pg-robot-side" data-side="designed">
        {refused}
      </div>
    );
  if (served.length === 0)
    return (
      <EmptyState title={MODEL_COPY.noPartsTitle} icon="box">
        {MODEL_COPY.noPartsBody}
      </EmptyState>
    );
  const key = (row: ServedModel) => `${row.part}/${row.facts.glbFile}`;
  const shown = served.find((row) => key(row) === chosen) ?? served[0];
  if (shown === undefined) return null;
  const url = modelFileRoute(base, shown.part, shown.facts.glbFile);
  return (
    <div className="pg-robot-side" data-side="designed">
      {served.length > 1 && (
        <div className="pg-model-choose" role="group" aria-label={MODEL_COPY.choosePart}>
          {served.map((row) => (
            <button
              key={key(row)}
              type="button"
              className="pg-btn pg-btn-browse pg-btn-sm"
              aria-pressed={row === shown}
              onClick={() => {
                setChosen(key(row));
              }}
            >
              {partWords(row.part)}
            </button>
          ))}
        </div>
      )}
      <ModelViewer
        key={url}
        url={url}
        label={`${MODEL_COPY.designed}: ${partWords(shown.part)}`}
        tag={MODEL_COPY.designed}
        caption={MODEL_COPY.designedCaption(partWords(shown.part))}
        facts={shown.facts}
        {...(engine === undefined ? {} : { engine })}
      />
      {refused}
    </div>
  );
}

export function RobotPanel({
  base,
  engine,
}: {
  /** The route base of the run whose parts are shown. */
  readonly base: string;
  readonly engine?: EngineLoader;
}) {
  const kit = useJson(KIT_ROUTE, kitModel);
  const noKit = kit.result?.ok === false && kit.result.refusal.status === 404;
  return (
    <section className="pg-card pg-panel pg-robot" aria-label={MODEL_COPY.robotTitle}>
      <header className="pg-panel-head">
        <h2 className="pg-panel-title">{MODEL_COPY.robotTitle}</h2>
      </header>
      <p className="pg-panel-note">{noKit ? MODEL_COPY.robotLedeNoKit : MODEL_COPY.robotLede}</p>
      <div className={noKit ? "pg-robot-sides pg-robot-sides-one" : "pg-robot-sides"}>
        {!noKit && <Kit kit={kit} engine={engine} />}
        <Designed base={base} engine={engine} />
      </div>
    </section>
  );
}
