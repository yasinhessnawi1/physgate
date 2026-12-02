/**
 * Drawings: the drawings made from a run's parts, read only.
 *
 * The list names each part's drawing with whether the part changed since, whether its sheet is
 * served and whether a person released it. One drawing shows its sheet, its title block, what its
 * record says of itself, the checker's lines with each verdict, and its release with a link to
 * the Queue, where a person decides: nothing is decided here, and nothing writes.
 *
 * The sheet is a file a run produced. It is drawn only as an image, from the server's route for
 * it, so a browser runs no script in it and loads nothing for it; the server refuses a file that
 * is more than a plain drawing, and then the reason is shown in its place.
 */
import "./drawings.css";

import { useEffect } from "react";

import {
  type DrawingDetail,
  drawingDetail,
  type DrawingRow,
  drawingRoute,
  drawingsListing,
  drawingsRoute,
  sheetRoute,
} from "../../api/drawings";
import { stepFileOf } from "../../api/buildFiles";
import type { RunConfig } from "../../api/records";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { sourceAttribute } from "../../design/components/data/source";
import { SourceChip } from "../../design/components/data/SourceChip";
import { Icon } from "../../design/components/icons/Icon";
import { StateBanner } from "../../design/components/status/StateBanner";
import { EmptyState, ErrorState, LoadingState } from "../../design/components/status/States";
import { VerdictBadge } from "../../design/components/verdict/VerdictBadge";
import { PartModel } from "../../models3d/PartModel";
import type { ViewProps } from "../../shell/header";
import { hrefFor } from "../../shell/route";
import { Download, DOWNLOAD_COPY, DownloadAll, DownloadsFrom } from "../common/Download";
import { useJson } from "../common/read";
import { RunSwitcher } from "../common/RunSwitcher";
import { phaseOfResult, runKey, runSource, useChosenRun } from "../common/runs";
import { Later } from "./Later";
import { Manual } from "../common/Manual";
import {
  CHECK_NAMES,
  DIMENSION_NAMES,
  DRAWINGS_COPY,
  FIELD_NAMES,
  LATER_NAMES,
  releaseWord,
  releaseWords,
  spaced,
  staleWord,
} from "./words";

const AREA = "orchestration";
const SLUG = "drawings";

/** This screen's address over ``run``, at one part. */
function partAddress(run: string, part: string): string {
  return hrefFor(AREA, SLUG, new URLSearchParams({ run, part }));
}

/** A checker's verdict: the design's badge for a pass or a fail, its own word for anything else. */
function Verdict({ verdict }: { readonly verdict: string }) {
  if (verdict === "passes") return <VerdictBadge verdict="pass" />;
  if (verdict === "fails") return <VerdictBadge verdict="fail" />;
  if (verdict === "stale")
    return (
      <span className="pg-badge pg-verdict pg-verdict-warn">
        <span className="pg-badge-glyph" aria-hidden="true">
          !
        </span>
        Stale
      </span>
    );
  // A verdict this screen has no words for: as written, dashed, never drawn like a pass.
  return <span className="pg-badge pg-verdict pg-verdict-unchecked">{verdict}</span>;
}

/** A neutral state word with its icon: a state is not a verdict. */
function State({
  icon,
  children,
  strong = false,
}: {
  readonly icon: "lock" | "minus" | "ban" | "clock" | "circle-dot";
  readonly children: string;
  readonly strong?: boolean;
}) {
  return (
    <span className={strong ? "pg-status pg-status-strong" : "pg-status"}>
      <Icon name={icon} size={12} />
      {children}
    </span>
  );
}

/** The label a drawing carries until a person released it, and it is current and passes. */
function ManufactureLabel({ not }: { readonly not: boolean }) {
  return not ? (
    <State icon="ban" strong>
      {DRAWINGS_COPY.notForManufacture}
    </State>
  ) : (
    <State icon="lock">{DRAWINGS_COPY.released}</State>
  );
}

function Row({
  row,
  run,
  chosen,
}: {
  readonly row: DrawingRow;
  readonly run: string;
  readonly chosen: string | null;
}) {
  if (row.kind === "unread")
    return (
      <li className="pg-drawing-row">
        <span className="pg-drawing-row-name">{DRAWINGS_COPY.rowUnread}</span>
        <span className="pg-muted">{row.error}</span>
      </li>
    );
  const on = row.part === chosen;
  return (
    <li className="pg-drawing-row">
      <a
        className={on ? "pg-run-link pg-run-link-on pg-hit" : "pg-run-link pg-hit"}
        aria-current={on ? "page" : undefined}
        href={partAddress(run, row.part)}
      >
        <span className="pg-drawing-row-name">{DRAWINGS_COPY.drawingOf(row.part)}</span>
      </a>
      {row.kind === "refused" ? (
        <span className="pg-muted">
          {DRAWINGS_COPY.rowRefused}: {row.reason}
        </span>
      ) : (
        <span className="pg-drawing-row-states">
          <ManufactureLabel not={row.notForManufacture} />
          {row.stale === "stale" ? (
            <Verdict verdict="stale" />
          ) : (
            <State icon={row.stale === "current" ? "circle-dot" : "minus"}>
              {staleWord(row.stale)}
            </State>
          )}
          <State icon={row.release === "released" ? "lock" : "clock"}>
            {releaseWord(row.release)}
          </State>
        </span>
      )}
    </li>
  );
}

function Facts({ facts }: { readonly facts: readonly (readonly [string, React.ReactNode])[] }) {
  return (
    <dl className="pg-drawing-facts">
      {facts.map(([name, value]) => (
        <div key={name} className="pg-drawing-fact">
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Sheet({ drawing, base }: { readonly drawing: DrawingDetail; readonly base: string }) {
  const { sheet } = drawing;
  return (
    <section className="pg-card pg-panel" aria-label={DRAWINGS_COPY.sheetTitle}>
      <header className="pg-panel-head">
        <h3 className="pg-panel-title">{DRAWINGS_COPY.sheetTitle}</h3>
        <ManufactureLabel not={drawing.notForManufacture} />
      </header>
      {sheet.state === "served" ? (
        <figure className="pg-drawing-sheet">
          {/* Only ever an image: a browser runs no script in an image and loads nothing for it. */}
          <img
            className="pg-drawing-sheet-image"
            src={sheetRoute(base, drawing.part)}
            alt={DRAWINGS_COPY.sheetAlt(drawing.part)}
          />
        </figure>
      ) : (
        <StateBanner kind="error" title={DRAWINGS_COPY.sheetRefused}>
          {sheet.reason ?? spaced(sheet.state)}
        </StateBanner>
      )}
      <p className="pg-panel-note pg-figure-line">
        {DRAWINGS_COPY.sheetFile} <Id value={sheet.file} copy={false} />{" "}
        <Quantity value={sheet.size.value} unit={sheet.size.unit} readable />{" "}
        <Id value={sheet.sha256} short={12} name="drawing file's sha256" />{" "}
        {sheet.state === "served" && <Download sha256={sheet.sha256} file={sheet.file} />}
      </p>
    </section>
  );
}

function Checks({ drawing }: { readonly drawing: DrawingDetail }) {
  return (
    <section className="pg-card pg-panel" aria-label={DRAWINGS_COPY.checksTitle}>
      <header className="pg-panel-head">
        <h3 className="pg-panel-title">{DRAWINGS_COPY.checksTitle}</h3>
      </header>
      {drawing.checks === null ? (
        <p className="pg-panel-empty">
          {DRAWINGS_COPY.checksNotRun}
          {drawing.stale.reason === null ? "." : `: ${drawing.stale.reason}.`}
        </p>
      ) : (
        <div className="pg-drawing-scroll">
          <table className="pg-drawing-table" aria-label={DRAWINGS_COPY.checksTitle}>
            <thead>
              <tr>
                <th scope="col">{DRAWINGS_COPY.check}</th>
                <th scope="col">{DRAWINGS_COPY.verdict}</th>
                <th scope="col">{DRAWINGS_COPY.found}</th>
              </tr>
            </thead>
            <tbody>
              {drawing.checks.map((line) => (
                <tr key={line.check} data-verdict={line.verdict}>
                  <th scope="row">{CHECK_NAMES[line.check] ?? spaced(line.check)}</th>
                  <td>
                    <Verdict verdict={line.verdict} />
                  </td>
                  <td className="pg-drawing-found">{line.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Release({ drawing, run }: { readonly drawing: DrawingDetail; readonly run: string }) {
  const { release } = drawing;
  const query = new URLSearchParams({ run });
  if (release.item !== null) query.set("item", release.item);
  return (
    <section className="pg-card pg-panel" aria-label={DRAWINGS_COPY.releaseTitle}>
      <header className="pg-panel-head">
        <h3 className="pg-panel-title">{DRAWINGS_COPY.releaseTitle}</h3>
        <State icon={release.state === "released" ? "lock" : "clock"}>
          {releaseWord(release.state)}
        </State>
      </header>
      <p className="pg-drawing-line">{releaseWords(release.state)}.</p>
      {release.state === "mismatch" && (
        <StateBanner kind="error" title={DRAWINGS_COPY.forgedTitle}>
          {DRAWINGS_COPY.forgedBody}
        </StateBanner>
      )}
      {release.reason !== null && <p className="pg-panel-note">{release.reason}.</p>}
      {(release.item !== null || release.decision !== null) && (
        <p className="pg-label">{DRAWINGS_COPY.inQueue}</p>
      )}
      {(release.item !== null || release.decision !== null) && (
        <Facts
          facts={[
            ...(release.item === null
              ? []
              : [
                  [
                    DRAWINGS_COPY.item,
                    <Id key="item" value={release.item} copy={false} />,
                  ] as const,
                ]),
            ...(release.decision === null
              ? []
              : [[DRAWINGS_COPY.decision, spaced(release.decision)] as const]),
          ]}
        />
      )}
      {release.claimedItem !== null && <p className="pg-label">{DRAWINGS_COPY.claimed}</p>}
      {release.claimedItem !== null && (
        <Facts
          facts={[
            [
              DRAWINGS_COPY.item,
              <Id key="claimed" value={release.claimedItem} copy={false} />,
            ] as const,
          ]}
        />
      )}
      <p className="pg-drawing-line">
        {DRAWINGS_COPY.decidedInQueue}{" "}
        <a className="pg-hit" href={hrefFor("collaboration", "approval-queue", query)}>
          {release.item === null ? DRAWINGS_COPY.openQueue : DRAWINGS_COPY.openItem}
        </a>
      </p>
    </section>
  );
}

function Detail({
  drawing,
  base,
  run,
  config,
}: {
  readonly drawing: DrawingDetail;
  readonly base: string;
  readonly run: string;
  readonly config: RunConfig;
}) {
  const { record, stale } = drawing;
  const source = runSource(config);
  const step = stepFileOf(drawing.later);
  return (
    <article
      className="pg-drawing"
      aria-label={DRAWINGS_COPY.drawingOf(drawing.part)}
      data-source={sourceAttribute(source)}
    >
      <header className="pg-drawing-head">
        <h2 className="pg-screen-title">{DRAWINGS_COPY.drawingOf(drawing.part)}</h2>
        <ManufactureLabel not={drawing.notForManufacture} />
        <SourceChip {...source} />
      </header>
      {drawing.notForManufacture ? (
        drawing.why.length > 0 && (
          <div className="pg-drawing-why">
            <span className="pg-label">{DRAWINGS_COPY.whyNot}</span>
            <ul>
              {drawing.why.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          </div>
        )
      ) : (
        <p className="pg-drawing-line">{DRAWINGS_COPY.releasedBody}</p>
      )}
      {stale.state === "stale" && (
        <StateBanner kind="error" title={DRAWINGS_COPY.staleTitle}>
          {DRAWINGS_COPY.staleBody}
        </StateBanner>
      )}
      {stale.state !== "stale" && stale.state !== "current" && (
        <StateBanner kind="queued" title={DRAWINGS_COPY.unknownTitle}>
          {stale.reason ?? staleWord(stale.state)}
        </StateBanner>
      )}
      <Facts
        facts={[
          [
            DRAWINGS_COPY.madeFrom,
            <Id
              key="made"
              value={stale.madeFrom}
              short={19}
              name="hash the drawing was made from"
            />,
          ],
          ...(stale.partNow === null
            ? []
            : [
                [
                  DRAWINGS_COPY.partNow,
                  <Id key="now" value={stale.partNow} short={19} name="part's hash now" />,
                ] as const,
              ]),
        ]}
      />
      <div className="pg-model-beside">
        <Sheet drawing={drawing} base={base} />
        <PartModel base={base} part={drawing.part} />
      </div>
      <div className="pg-drawing-columns">
        <section className="pg-card pg-panel" aria-label={DRAWINGS_COPY.titleBlockTitle}>
          <header className="pg-panel-head">
            <h3 className="pg-panel-title">{DRAWINGS_COPY.titleBlockTitle}</h3>
          </header>
          <div className="pg-drawing-scroll">
            <table className="pg-drawing-table" aria-label={DRAWINGS_COPY.titleBlockTitle}>
              <thead>
                <tr>
                  <th scope="col">{DRAWINGS_COPY.field}</th>
                  <th scope="col">{DRAWINGS_COPY.value}</th>
                </tr>
              </thead>
              <tbody>
                {drawing.titleBlock.map(({ field, value }) => (
                  <tr key={field} data-field={field}>
                    <th scope="row">{FIELD_NAMES[field] ?? spaced(field)}</th>
                    <td className="pg-drawing-value">{value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="pg-card pg-panel" aria-label={DRAWINGS_COPY.recordTitle}>
          <header className="pg-panel-head">
            <h3 className="pg-panel-title">{DRAWINGS_COPY.recordTitle}</h3>
          </header>
          <Facts
            facts={[
              ...record.overall.map(
                ([name, q]) =>
                  [
                    DIMENSION_NAMES[name] ?? spaced(name),
                    <Quantity key={name} value={q.value} unit={q.unit} />,
                  ] as const,
              ),
              ...(
                [
                  [DRAWINGS_COPY.sheetSize, record.sheetSize],
                  [DRAWINGS_COPY.scale, record.scale],
                  [DRAWINGS_COPY.units, record.units],
                  [DRAWINGS_COPY.projection, record.projectionMethod],
                ] as const
              ).flatMap(([name, value]) => (value === null ? [] : [[name, value] as const])),
              [
                DRAWINGS_COPY.recordFile,
                <span key="record" className="pg-figure-line">
                  <Id value={drawing.recordFile} copy={false} />{" "}
                  <Id value={drawing.recordSha256} short={12} name="record's sha256" />{" "}
                  <Download sha256={drawing.recordSha256} file={drawing.recordFile} />
                </span>,
              ],
            ]}
          />
          {step !== null && (
            <p className="pg-panel-note pg-figure-line" data-step-file={step.file}>
              {DOWNLOAD_COPY.stepFile} <Id value={step.file} copy={false} />{" "}
              <Download sha256={step.sha256} file={step.file} />
            </p>
          )}
          {record.shown !== null && (
            <p className="pg-panel-note">
              <span className="pg-label">{DRAWINGS_COPY.whatIsShown}</span> {record.shown}.
            </p>
          )}
          {record.leftOut !== null && (
            <p className="pg-panel-note">
              <span className="pg-label">{DRAWINGS_COPY.leftOut}</span> {record.leftOut}.
            </p>
          )}
        </section>
      </div>
      <Checks drawing={drawing} />
      <Release drawing={drawing} run={run} />
      {drawing.later.length > 0 && (
        <section className="pg-card pg-panel" aria-label={DRAWINGS_COPY.laterTitle}>
          <header className="pg-panel-head">
            <h3 className="pg-panel-title">{DRAWINGS_COPY.laterTitle}</h3>
          </header>
          {drawing.later.map(([name, value]) => (
            <div key={name} className="pg-drawing-later" data-record-field={name}>
              <h4 className="pg-drawing-later-title">{LATER_NAMES[name] ?? spaced(name)}</h4>
              <Later value={value} />
            </div>
          ))}
        </section>
      )}
    </article>
  );
}

function Body({
  rows,
  base,
  run,
  config,
  wanted,
}: {
  readonly rows: readonly DrawingRow[];
  readonly base: string;
  readonly run: string;
  readonly config: RunConfig;
  readonly wanted: string | null;
}) {
  const parts = rows.flatMap((row) => (row.kind === "unread" ? [] : [row.part]));
  const part = parts.find((p) => p === wanted) ?? parts[0] ?? null;
  const detail = useJson(part === null ? null : drawingRoute(base, part), drawingDetail);
  return (
    <div className="pg-drawings">
      <nav className="pg-card pg-panel pg-drawing-list" aria-label={DRAWINGS_COPY.listTitle}>
        <h2 className="pg-panel-title">{DRAWINGS_COPY.listTitle}</h2>
        <ul className="pg-drawing-rows">
          {rows.map((row, i) => (
            <Row
              key={row.kind === "unread" ? `unread-${String(i)}` : row.part}
              row={row}
              run={run}
              chosen={part}
            />
          ))}
        </ul>
      </nav>
      {part === null ? null : detail.result === null ? (
        <LoadingState reading={DRAWINGS_COPY.readingDrawing} />
      ) : !detail.result.ok ? (
        <ErrorState
          title={DRAWINGS_COPY.drawingError}
          {...detail.result.refusal}
          route={detail.route}
          onRetry={detail.again}
        />
      ) : (
        <DownloadsFrom base={base}>
          <Detail drawing={detail.result.value} base={base} run={run} config={config} />
        </DownloadsFrom>
      )}
    </div>
  );
}

export default function Drawings({ setHeader, query }: ViewProps) {
  const chosen = useChosenRun(query);
  const { runs, config, status, base, label } = chosen;
  const listing = useJson(base === null ? null : drawingsRoute(base), drawingsListing);
  const configValue = config?.ok === true ? config.value : undefined;
  const phase = phaseOfResult(status);
  const going = phase === "going";
  useEffect(() => {
    if (runs?.ok === true && runs.value.length === 0)
      setHeader({ title: DRAWINGS_COPY.title, runState: "none" });
    else if (config?.ok === false || runs?.ok === false || listing.result?.ok === false)
      setHeader({ title: DRAWINGS_COPY.title, runState: "unread" });
    else if (configValue !== undefined)
      setHeader({
        title: DRAWINGS_COPY.title,
        source: runSource(configValue),
        gateMode: configValue.gateMode,
        osLayer: configValue.osLayer,
        inProgress: going,
        phase,
        standing: chosen.standing,
        ...(label === undefined ? {} : { run: label }),
      });
  }, [runs, config, configValue, going, phase, chosen.standing, label, setHeader, listing.result]);
  const lede = <p className="pg-screen-lead">{DRAWINGS_COPY.lede}</p>;
  if (runs === null)
    return (
      <div className="pg-screen">
        {lede}
        <LoadingState reading="the run list" />
      </div>
    );
  if (!runs.ok)
    return (
      <div className="pg-screen">
        {lede}
        <ErrorState title="The run list could not be read" {...runs.refusal} route="/api/runs" />
      </div>
    );
  if (chosen.chosen === undefined || base === null)
    return (
      <div className="pg-screen">
        {lede}
        <EmptyState title={DRAWINGS_COPY.noRunTitle}>{DRAWINGS_COPY.noRunBody}</EmptyState>
      </div>
    );
  const run = runKey(chosen.chosen);
  let body;
  if (config === null || listing.result === null)
    body = <LoadingState reading={DRAWINGS_COPY.readingRun} />;
  else if (!config.ok)
    body = (
      <ErrorState
        title="The run's configuration could not be read"
        {...config.refusal}
        onRetry={chosen.again}
      />
    );
  else if (!listing.result.ok)
    body = (
      <ErrorState
        title={DRAWINGS_COPY.listError}
        {...listing.result.refusal}
        route={listing.route}
        onRetry={listing.again}
      />
    );
  else if (listing.result.value.length === 0)
    body = (
      <EmptyState title={DRAWINGS_COPY.noneTitle} icon="pencil">
        {DRAWINGS_COPY.noneBody}
      </EmptyState>
    );
  else
    body = (
      <Body
        rows={listing.result.value}
        base={base}
        run={run}
        config={config.value}
        wanted={query.get("part")}
      />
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
      {lede}
      {listing.result?.ok === true && listing.result.value.length > 0 && (
        <div>
          <DownloadAll base={base} />
        </div>
      )}
      {body}
      {config?.ok === true && <Manual base={base} />}
    </div>
  );
}
