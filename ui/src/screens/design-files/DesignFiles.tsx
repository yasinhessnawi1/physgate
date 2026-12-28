/**
 * Design files: what a run's mechanical and electrical modules made, read only.
 *
 * The list names each module that holds a part or a schematic. One module shows each part's
 * result record (every quantity with its unit, in the unit an engineer reads it in, the exact
 * recorded figure on hover and in the part's technical details), its exported files by name and
 * size, and each schematic's rules-check report, netlist and parts list. A file's sha256 and how
 * it stands against its record are internals: they are in the technical details, and a file whose
 * bytes are not the ones its record names is marked as changed, in the list, at the module's head
 * and on its own line, in red.
 *
 * Every file is as the module recorded it, and the screen says so: no file here is checked by
 * the harness. Beside a parts list the screen shows what the server sends of the
 * bill-of-materials check: each line's verdict and its import VAT and customs flags where the
 * server joined the line by its maker's part number, and every line of the check it joined to
 * none, all labelled as example prices. A schematic is drawn in the page from the module's own
 * KiCad file by the bundled viewer (``SchematicViewer``), to move, zoom and click a part in. A
 * picture of it is shown only when a person had KiCad make one after the run and the server
 * serves it through its record, and then only as an image, where a browser runs no script and
 * loads nothing; the screen says what made it, and says "changed since recorded" in its place
 * when its bytes or the schematic's are not the ones the record names. The picture is what is
 * shown while the drawing is made and wherever it cannot be, and stays one click away after.
 *
 * A firmware module shows its committed files with the rest, the server's sentence that no
 * harness check is made on them, each simulation record's criteria as the record words them (met,
 * not met, or the record's own value; a result text the server cut is said to be cut), and the
 * image a person built after the run: "no image was built", or, served through its record, whether
 * it is the simulated image's bytes, with a download of its ELF and its HEX. A rebuilt image that
 * differs is said to, and nothing is offered as the simulated image.
 */
import "./design-files.css";

import { type ReactNode, useEffect } from "react";

import {
  type BillOfMaterials,
  type BomLine,
  type Circuit,
  designFilesRoute,
  type Criterion,
  type ExportState,
  type FileRow,
  type Firmware,
  type FirmwareImage,
  type ImageFile,
  type ModuleDetail,
  moduleDetail,
  type ModuleRow,
  moduleRoute,
  modulesListing,
  type Part,
  type RecordedQuantity,
  schematicImageRoute,
  type Simulation,
} from "../../api/designFiles";
import type { RunConfig } from "../../api/records";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { TechnicalDetails, type TechnicalRow } from "../../design/components/data/TechnicalDetails";
import { engineeringScale, unitLabel, valueLabel } from "../../design/quantity";
import { sourceAttribute } from "../../design/components/data/source";
import { SourceChip } from "../../design/components/data/SourceChip";
import { Icon } from "../../design/components/icons/Icon";
import { StateBanner } from "../../design/components/status/StateBanner";
import { EmptyState, ErrorState, LoadingState } from "../../design/components/status/States";
import type { ViewProps } from "../../shell/header";
import { hrefFor } from "../../shell/route";
import { Download, DownloadAll, DownloadsFrom } from "../common/Download";
import { useJson } from "../common/read";
import { RunSwitcher } from "../common/RunSwitcher";
import { phaseOfResult, runKey, runSource, useChosenRun } from "../common/runs";
import { SchematicViewer, schematicSourceRoute } from "./SchematicViewer";
import {
  bomFlag,
  bomRegion,
  bomRowState,
  bomVerdict,
  DESIGN_FILES_COPY as COPY,
  fileKind,
  imageWords,
  metWords,
  QUANTITY_NAMES,
  spaced,
  standingWords,
} from "./words";

const AREA = "orchestration";
const SLUG = "design-files";
/** The Drawings view, in this screen's area: it is linked by its route alone, never imported. */
const DRAWINGS_SLUG = "drawings";

/** This screen's address over ``run``, at one module. */
function moduleAddress(run: string, subtask: string): string {
  return hrefFor(AREA, SLUG, new URLSearchParams({ run, module: subtask }));
}

/** A neutral state word with its icon: a state is not a verdict. */
function State({
  icon,
  children,
  strong = false,
}: {
  readonly icon: "minus" | "ban" | "circle-dot" | "git-compare";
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

/** How many of something a report holds: a count, in the figures' face. */
function Count({ n }: { readonly n: number }) {
  return <span className="pg-design-number">{String(n)}</span>;
}

/** How a file stands against its record: only a match reads as the recorded file. */
function Standing({ state }: { readonly state: string }) {
  if (state === "matches") return <State icon="circle-dot">{standingWords(state)}</State>;
  if (state === "changed" || state === "conflict")
    return (
      <State icon="git-compare" strong>
        {standingWords(state)}
      </State>
    );
  if (state === "missing" || state === "refused")
    return <State icon="ban">{standingWords(state)}</State>;
  return <State icon="minus">{standingWords(state)}</State>;
}

function Facts({ facts }: { readonly facts: readonly (readonly [string, ReactNode])[] }) {
  return (
    <dl className="pg-design-facts">
      {facts.map(([name, value]) => (
        <div key={name} className="pg-design-fact">
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Panel({
  title,
  aside,
  children,
}: {
  readonly title: string;
  readonly aside?: ReactNode;
  readonly children: ReactNode;
}) {
  return (
    <section className="pg-card pg-panel" aria-label={title}>
      <header className="pg-panel-head">
        <h3 className="pg-panel-title">{title}</h3>
        {aside}
      </header>
      {children}
    </section>
  );
}

function Row({
  row,
  run,
  chosen,
}: {
  readonly row: ModuleRow;
  readonly run: string;
  readonly chosen: string | null;
}) {
  if (row.kind === "unread")
    return (
      <li className="pg-design-row">
        <span className="pg-design-row-name">{COPY.rowUnread}</span>
        <span className="pg-muted">{row.error}</span>
      </li>
    );
  const on = row.subtask === chosen;
  return (
    <li className="pg-design-row">
      <a
        className={on ? "pg-run-link pg-run-link-on pg-hit" : "pg-run-link pg-hit"}
        aria-current={on ? "page" : undefined}
        href={moduleAddress(run, row.subtask)}
      >
        <span className="pg-design-row-name">{COPY.moduleOf(row.name)}</span>
      </a>
      <span className="pg-muted">{row.role}</span>
      {row.kind === "refused" ? (
        <span className="pg-muted">
          {COPY.rowRefused}: {row.reason}
        </span>
      ) : (
        <span className="pg-design-row-states">
          {row.parts.map((part) => (
            <State key={`part-${part}`} icon="minus">
              {COPY.partOf(part)}
            </State>
          ))}
          {row.circuits.map((name) => (
            <State key={`circuit-${name}`} icon="minus">
              {COPY.schematicOf(name)}
            </State>
          ))}
          {row.firmware !== null && (
            <State icon="minus">{COPY.firmwareOf(row.firmware.files)}</State>
          )}
          {row.changed > 0 && <Standing state="changed" />}
        </span>
      )}
    </li>
  );
}

/** Every figure of a recorded value, in order: one, three, or rows of them. */
function figuresOf(value: RecordedQuantity["value"]): number[] {
  if (typeof value === "number") return [value];
  return (value as readonly (number | readonly number[])[]).flatMap((one) =>
    typeof one === "number" ? [one] : [...one],
  );
}

/**
 * One recorded value with its unit, as an engineer reads it: three significant figures, in one
 * unit for the whole value chosen by its largest figure (a vector or a matrix never mixes units).
 * The exact recorded figure is each figure's hover, and the part's technical details.
 */
function Recorded({ quantity }: { readonly quantity: RecordedQuantity }) {
  const { value, unit } = quantity;
  const figures = figuresOf(value);
  const found = engineeringScale(figures, unit);
  const scale =
    found === null
      ? undefined
      : { scale: found, largest: Math.max(...figures.map((one) => Math.abs(one))) };
  const one = (figure: number, key?: number) => (
    <Quantity
      key={key}
      value={figure}
      unit={unit}
      readable
      {...(scale === undefined ? {} : { scale })}
    />
  );
  if (typeof value === "number") return one(value);
  if (value.every((item) => typeof item === "number"))
    return (
      <span className="pg-design-vector">
        {/* A recorded list has no keys of its own: its place is its name. */}
        {value.map((item, i) => one(item, i))}
      </span>
    );
  return (
    <span className="pg-design-matrix">
      {value.map((line, i) => (
        <span key={i} className="pg-design-matrix-row">
          {line.map((item, j) => one(item, j))}
        </span>
      ))}
    </span>
  );
}

/** A recorded value exactly as the record wrote it, for the technical details. */
function exactly(quantity: RecordedQuantity): string {
  const unit = unitLabel(quantity.unit);
  const { value } = quantity;
  if (typeof value === "number") return `${valueLabel(value)} ${unit}`;
  return `${value
    .map((item) =>
      typeof item === "number"
        ? valueLabel(item)
        : `(${item.map((figure) => valueLabel(figure)).join(", ")})`,
    )
    .join(", ")} ${unit}`;
}

function Quantities({
  title,
  quantities,
}: {
  readonly title: string;
  readonly quantities: readonly RecordedQuantity[];
}) {
  return (
    <div className="pg-design-scroll">
      <table className="pg-design-table" aria-label={title}>
        <thead>
          <tr>
            <th scope="col">{COPY.quantity}</th>
            <th scope="col">{COPY.value}</th>
            <th scope="col">{COPY.note}</th>
          </tr>
        </thead>
        <tbody>
          {quantities.map((quantity) => (
            <tr key={quantity.name} data-quantity={quantity.name}>
              <th scope="row">{QUANTITY_NAMES[quantity.name] ?? spaced(quantity.name)}</th>
              <td>
                <Recorded quantity={quantity} />
              </td>
              <td className="pg-design-found">
                {quantity.notes.map(([name, note]) => (
                  <span key={name} className="pg-design-note">
                    <span className="pg-label">{spaced(name)}</span> {note}
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * How a file stands against its record, said on its row only where it is not the recorded file:
 * changed, disagreed about, missing or unread in red, not named by any record in grey. A match is
 * the normal case and says nothing here; it is in the technical details.
 */
function NotAsRecorded({ row }: { readonly row: FileRow }) {
  if (row.state === "matches") return null;
  const warn = row.state !== "not_recorded";
  return (
    <span
      className={warn ? "pg-design-standing pg-design-warning" : "pg-design-standing"}
      data-warning={warn ? "yes" : "no"}
    >
      <Standing state={row.state} />
      {row.reason !== null && <span>{row.reason}</span>}
      {row.state === "changed" && row.recorded !== null && (
        <span className="pg-figure-line">
          {COPY.recordedAs}{" "}
          <Quantity value={row.recorded.size.value} unit={row.recorded.size.unit} readable />{" "}
          <Id
            value={row.recorded.sha256}
            short={12}
            name={`sha256 the record names for ${row.file}`}
          />
        </span>
      )}
    </span>
  );
}

/** Each file's fingerprint and how it stands against its record: the fold's rows. */
function fileFacts(rows: readonly FileRow[]): TechnicalRow[] {
  return rows.map((row) => [
    row.file,
    <span key={row.file} className="pg-figure-line" data-file-facts={row.file}>
      {row.sha256 === null ? null : (
        <>
          <Id value={row.sha256} name={`sha256 of ${row.file}`} />{" "}
        </>
      )}
      {row.size === null ? null : (
        <>
          <Quantity value={row.size.value} unit={row.size.unit} />{" "}
        </>
      )}
      <Standing state={row.state} />
    </span>,
  ]);
}

function Files({ title, rows }: { readonly title: string; readonly rows: readonly FileRow[] }) {
  return (
    <>
      <div className="pg-design-scroll">
        <table className="pg-design-table" aria-label={title}>
          <thead>
            <tr>
              <th scope="col">{COPY.kind}</th>
              <th scope="col">{COPY.file}</th>
              <th scope="col">{COPY.size}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.file} data-file={row.file} data-standing={row.state}>
                <th scope="row">{fileKind(row.file)}</th>
                <td>
                  <span className="pg-design-file">
                    <span>
                      <Id value={row.file} copy={false} />{" "}
                      {row.sha256 !== null && <Download sha256={row.sha256} file={row.file} />}
                    </span>
                    <NotAsRecorded row={row} />
                  </span>
                </td>
                <td>
                  {row.size !== null && (
                    <Quantity value={row.size.value} unit={row.size.unit} readable />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TechnicalDetails rows={fileFacts(rows)} summary={COPY.filesDetails} />
    </>
  );
}

function PartPanel({
  part,
  files,
  run,
}: {
  readonly part: Part;
  readonly files: readonly FileRow[];
  readonly run: string;
}) {
  if (part.kind === "refused")
    return (
      <Panel title={COPY.partOf(part.part)}>
        <StateBanner kind="error" title={COPY.partRefused}>
          {part.reason}
        </StateBanner>
        <p className="pg-panel-note pg-figure-line">
          {COPY.record} <Id value={part.recordFile} copy={false} />
        </p>
      </Panel>
    );
  const exported = files.filter((row) => part.exports.includes(row.file));
  return (
    <Panel title={COPY.partOf(part.part)} aside={<State icon="minus">{COPY.asRecorded}</State>}>
      <Facts
        facts={[
          [
            COPY.record,
            <span key="record" className="pg-figure-line">
              <Id value={part.recordFile} copy={false} />{" "}
              <Download sha256={part.recordSha256} file={part.recordFile} />
            </span>,
          ],
          ...(part.libraries.length === 0
            ? []
            : [
                [
                  COPY.libraries,
                  part.libraries.map((one) => `${one.name} ${one.version}`).join(", "),
                ] as const,
              ]),
        ]}
      />
      <h4 className="pg-design-subtitle">{COPY.valuesTitle}</h4>
      <Quantities title={COPY.valuesTitle} quantities={part.values} />
      {part.inputs.length > 0 && (
        <>
          <h4 className="pg-design-subtitle">{COPY.inputsTitle}</h4>
          <Quantities title={COPY.inputsTitle} quantities={part.inputs} />
        </>
      )}
      <TechnicalDetails
        summary={COPY.valuesDetails}
        rows={[
          [COPY.geometryHash, <Id key="hash" value={part.geometryHash} name="geometry hash" />],
          [
            COPY.recordFingerprint,
            <span key="record" className="pg-figure-line">
              <Id value={part.recordSha256} name="result record's sha256" />{" "}
              <Quantity value={part.recordSize.value} unit={part.recordSize.unit} />
            </span>,
          ],
          ...[...part.values, ...part.inputs].map((quantity): TechnicalRow => [
            QUANTITY_NAMES[quantity.name] ?? spaced(quantity.name),
            <span key={quantity.name} className="pg-design-number pg-design-exact">
              {exactly(quantity)}
            </span>,
          ]),
        ]}
      />
      <h4 className="pg-design-subtitle">{COPY.filesTitle}</h4>
      <Files title={`${COPY.filesTitle} of ${part.part}`} rows={exported} />
      <p className="pg-design-line">
        {part.drawn ? (
          <a
            className="pg-hit"
            href={hrefFor(AREA, DRAWINGS_SLUG, new URLSearchParams({ run, part: part.part }))}
          >
            {COPY.drawingLink}
          </a>
        ) : (
          COPY.noDrawing
        )}
      </p>
    </Panel>
  );
}

/** An export that was not read: that the module holds none, or why it is not shown. */
function NotRead({ found, none }: { readonly found: ExportState; readonly none: string }) {
  if (found.state === "none") return <p className="pg-panel-empty">{none}</p>;
  return (
    <StateBanner kind="error" title={COPY.exportRefused}>
      {found.reason ?? spaced(found.state)}
    </StateBanner>
  );
}

/** The line under an export: its file, and how it stands against its record. */
function FileLine({ row }: { readonly row: FileRow | undefined }) {
  if (row === undefined) return null;
  return (
    <p className="pg-panel-note pg-figure-line" data-file={row.file} data-standing={row.state}>
      {COPY.file} <Id value={row.file} copy={false} />{" "}
      {row.size !== null && <Quantity value={row.size.value} unit={row.size.unit} readable />}{" "}
      {row.sha256 !== null && <Download sha256={row.sha256} file={row.file} />}{" "}
      <NotAsRecorded row={row} />
    </p>
  );
}

function DateFact({
  date,
  fixed,
}: {
  readonly date: string | null;
  readonly fixed: boolean;
}): readonly (readonly [string, ReactNode])[] {
  if (date === null) return [];
  return [
    [
      COPY.reportDate,
      <span key="date">
        <span className="pg-design-number">{date}</span>
        {fixed && <span className="pg-muted">: {COPY.fixedDate}</span>}
      </span>,
    ],
  ];
}

function RulesCheck({
  circuit,
  row,
}: {
  readonly circuit: Circuit;
  readonly row: FileRow | undefined;
}) {
  const { read } = circuit.rulesCheck;
  if (read === null)
    return (
      <Panel title={COPY.rulesTitle}>
        <NotRead found={circuit.rulesCheck} none={COPY.rulesNone} />
        <FileLine row={row} />
      </Panel>
    );
  const listed = read.findings.length + read.exclusions.length;
  return (
    <Panel title={COPY.rulesTitle} aside={<State icon="minus">{COPY.asRecorded}</State>}>
      <Facts
        facts={[
          [COPY.errors, <Count key="errors" n={read.errors} />],
          [COPY.warnings, <Count key="warnings" n={read.warnings} />],
          [COPY.exclusions, <Count key="excl" n={read.exclusions.length} />],
          ...DateFact({ date: read.date, fixed: read.dateIsFixed }),
          [COPY.tool, read.toolVersion],
          [COPY.sheets, <Count key="sheets" n={read.sheets} />],
        ]}
      />
      <h4 className="pg-design-subtitle">{COPY.findingsTitle}</h4>
      {listed < read.total && (
        <p className="pg-panel-note">{COPY.findingsCut(listed, read.total)}</p>
      )}
      {read.findings.length === 0 ? (
        // Said only of a report that counts none, never of a list the server cut before them.
        read.errors + read.warnings === 0 && <p className="pg-panel-empty">{COPY.noFindings}</p>
      ) : (
        <div className="pg-design-scroll">
          <table className="pg-design-table" aria-label={COPY.findingsTitle}>
            <thead>
              <tr>
                <th scope="col">{COPY.severity}</th>
                <th scope="col">{COPY.finding}</th>
                <th scope="col">{COPY.where}</th>
              </tr>
            </thead>
            <tbody>
              {read.findings.map((found, i) => (
                // The report gives a finding no id: its place in the report is its key.
                <tr key={i} data-severity={found.severity}>
                  <th scope="row">{spaced(found.severity)}</th>
                  <td>{found.description || spaced(found.type)}</td>
                  <td className="pg-design-found">{found.items.join("; ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h4 className="pg-design-subtitle">{COPY.exclusionsTitle}</h4>
      {read.exclusions.length === 0 ? (
        <p className="pg-panel-empty">{COPY.noExclusions}</p>
      ) : (
        <div className="pg-design-scroll">
          <table className="pg-design-table" aria-label={COPY.exclusionsTitle}>
            <thead>
              <tr>
                <th scope="col">{COPY.finding}</th>
                <th scope="col">{COPY.where}</th>
                <th scope="col">{COPY.reason}</th>
              </tr>
            </thead>
            <tbody>
              {read.exclusions.map((found, i) => (
                <tr key={i} data-reasoned={found.reason === null ? "no" : "yes"}>
                  <th scope="row">{found.description || spaced(found.type)}</th>
                  <td className="pg-design-found">{found.items.join("; ")}</td>
                  <td>{found.reason ?? <State icon="minus">{COPY.noReason}</State>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {read.ignoredChecks.length > 0 && (
        <>
          <h4 className="pg-design-subtitle">{COPY.ignoredTitle}</h4>
          <ul className="pg-design-list">
            {read.ignoredChecks.map((check) => (
              <li key={check.key}>{check.description || spaced(check.key)}</li>
            ))}
          </ul>
        </>
      )}
      <FileLine row={row} />
    </Panel>
  );
}

function NetlistPanel({
  circuit,
  row,
}: {
  readonly circuit: Circuit;
  readonly row: FileRow | undefined;
}) {
  const { read } = circuit.netlist;
  if (read === null)
    return (
      <Panel title={COPY.netlistTitle}>
        <NotRead found={circuit.netlist} none={COPY.netlistNone} />
        <FileLine row={row} />
      </Panel>
    );
  const shown = read.nets.reduce((sum, net) => sum + net.connections.length, 0);
  return (
    <Panel title={COPY.netlistTitle} aside={<State icon="minus">{COPY.asRecorded}</State>}>
      <p className="pg-design-line">{COPY.netlistCounts(read.netsTotal, read.components)}.</p>
      <div className="pg-design-scroll">
        <table className="pg-design-table" aria-label={COPY.netlistTitle}>
          <thead>
            <tr>
              <th scope="col">{COPY.net}</th>
              <th scope="col">{COPY.reference}</th>
              <th scope="col">{COPY.pin}</th>
              <th scope="col">{COPY.pinFunction}</th>
              <th scope="col">{COPY.pinType}</th>
            </tr>
          </thead>
          <tbody>
            {read.nets.flatMap((net) => [
              ...(net.connections.length > 0
                ? []
                : [
                    <tr key={`${net.code}-${net.name}`} data-net={net.name}>
                      <th scope="row">
                        <span className="pg-visually-hidden">Net </span>
                        <span className="pg-design-number">{net.name}</span>
                      </th>
                      <td colSpan={4}>
                        {(net.connectionsTotal ?? 0) > 0
                          ? COPY.pinsNotListed(net.connectionsTotal ?? 0)
                          : COPY.noPinListed}
                      </td>
                    </tr>,
                  ]),
              ...net.connections.map((joined, i) => (
                <tr
                  // A net's connections have no id of their own: the net and the place name one.
                  key={`${net.code}-${net.name}-${String(i)}`}
                  data-net={net.name}
                >
                  <th scope="row">
                    <span className="pg-visually-hidden">Net </span>
                    <span className="pg-design-number">{net.name}</span>
                  </th>
                  <td className="pg-design-number">{joined.reference}</td>
                  <td className="pg-design-number">{joined.pin}</td>
                  <td>{joined.function}</td>
                  <td>{joined.type}</td>
                </tr>
              )),
            ])}
          </tbody>
        </table>
      </div>
      {read.connectionsTotal !== null && shown < read.connectionsTotal && (
        <p className="pg-panel-note">{COPY.connectionsCut(shown, read.connectionsTotal)}</p>
      )}
      {read.nets.length < read.netsTotal && (
        <p className="pg-panel-note">{COPY.moreRows(read.nets.length, read.netsTotal)}</p>
      )}
      <Facts
        facts={[[COPY.tool, read.tool], ...DateFact({ date: read.date, fixed: read.dateIsFixed })]}
      />
      <FileLine row={row} />
    </Panel>
  );
}

/** The three cells a line of the parts list gets where the server joined the list. */
function BomCells({ bom, index }: { readonly bom: BillOfMaterials; readonly index: number }) {
  const answer = bom.rows[index];
  const line = answer?.line ?? null;
  if (answer === undefined || line === null)
    // No verdict on this line: the cell says why, and no flag is drawn as cleared.
    return (
      <td className="pg-design-cell" colSpan={3} data-bom-row={answer?.state ?? "none"}>
        {answer === undefined ? "" : bomRowState(answer.state)}
      </td>
    );
  return (
    <>
      <td
        className="pg-design-cell"
        data-bom-row={answer.state}
        data-bom-verdict={line.verdict}
        data-bom-compared={line.comparedWithSheet ?? undefined}
      >
        {bomVerdict(line.verdict)}
        <NotCompared line={line} />
      </td>
      <td className="pg-design-cell" data-bom-import-vat={line.importVat}>
        {bomFlag(line.importVat)}
      </td>
      <td className="pg-design-cell" data-bom-customs={line.customs}>
        {bomFlag(line.customs)}
      </td>
    </>
  );
}

/**
 * Where the sheet's entry states no part number, the plan's number was compared with nothing: the
 * verdict is of the sheet's figures for the line's node, and the line says so.
 */
function NotCompared({ line }: { readonly line: BomLine }) {
  if (line.comparedWithSheet !== "sheet names none") return null;
  return <span className="pg-panel-note"> ({COPY.bomNotCompared})</span>;
}

/** Every line of the check no line of the list is joined to: never out of sight. */
function BomUnmatched({
  lines,
  total,
}: {
  readonly lines: readonly BomLine[];
  readonly total: number;
}) {
  if (lines.length === 0) return null;
  return (
    <div className="pg-design-scroll">
      {total > lines.length && (
        <p className="pg-panel-note">{COPY.bomMoreLines(lines.length, total)}</p>
      )}
      <table className="pg-design-table" aria-label={COPY.bomUnmatchedTitle}>
        <caption className="pg-panel-note">{COPY.bomUnmatchedTitle}</caption>
        <thead>
          <tr>
            <th scope="col">{COPY.bomLine}</th>
            <th scope="col">{COPY.bomPartNumber}</th>
            <th scope="col">{COPY.bomVerdict}</th>
            <th scope="col">{COPY.bomShipsFrom}</th>
            <th scope="col">{COPY.bomImportVat}</th>
            <th scope="col">{COPY.bomCustoms}</th>
            <th scope="col">{COPY.bomFailed}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={line.node} data-bom-unmatched={line.node}>
              <th scope="row">
                <span className="pg-design-number">{line.node}</span> {line.label}
              </th>
              <td className="pg-design-cell">
                {line.partNumber ?? COPY.bomNotChosen}
                <NotCompared line={line} />
              </td>
              <td className="pg-design-cell" data-bom-verdict={line.verdict}>
                {bomVerdict(line.verdict)}
              </td>
              <td className="pg-design-cell">{bomRegion(line.shipsFrom)}</td>
              <td className="pg-design-cell" data-bom-import-vat={line.importVat}>
                {bomFlag(line.importVat)}
              </td>
              <td className="pg-design-cell" data-bom-customs={line.customs}>
                {bomFlag(line.customs)}
              </td>
              <td className="pg-design-cell">
                {line.failed.length === 0 ? COPY.bomNothingFailed : line.failed.join("; ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PartsListPanel({
  circuit,
  row,
}: {
  readonly circuit: Circuit;
  readonly row: FileRow | undefined;
}) {
  const { read } = circuit.partsList;
  if (read === null)
    return (
      <Panel title={COPY.partsTitle}>
        <NotRead found={circuit.partsList} none={COPY.partsNone} />
        <FileLine row={row} />
      </Panel>
    );
  const bom = read.billOfMaterials;
  // Only the server's own word joins the list: any other state draws no verdict column.
  const joined = bom.state === "joined";
  return (
    <Panel title={COPY.partsTitle} aside={<State icon="minus">{COPY.asRecorded}</State>}>
      <div className="pg-design-scroll">
        <table className="pg-design-table" aria-label={COPY.partsTitle}>
          <thead>
            <tr>
              {read.columns.map((column, i) => (
                // The list's own header, in its own order.
                <th key={i} scope="col">
                  {column}
                </th>
              ))}
              {joined && (
                // Not the list's: the check's answers, said to be against example prices.
                <>
                  <th scope="col">{COPY.bomVerdict}</th>
                  <th scope="col">{COPY.bomImportVat}</th>
                  <th scope="col">{COPY.bomCustoms}</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {read.rows.map((cells, r) => (
              <tr key={r}>
                {cells.map((cell, c) =>
                  c === 0 ? (
                    <th key={c} scope="row">
                      <span className="pg-visually-hidden">{read.columns[0]} </span>
                      <span className="pg-design-number">{cell}</span>
                    </th>
                  ) : (
                    <td key={c} className="pg-design-cell">
                      {cell}
                    </td>
                  ),
                )}
                {joined && <BomCells bom={bom} index={r} />}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {read.rows.length < read.rowsTotal && (
        <p className="pg-panel-note">{COPY.moreRows(read.rows.length, read.rowsTotal)}</p>
      )}
      <p className="pg-design-line">
        {read.partNumberColumn === null
          ? COPY.noPartNumber
          : COPY.partNumberIn(read.partNumberColumn)}
      </p>
      {joined ? (
        <p className="pg-panel-note" data-bill-of-materials={bom.state}>
          <span className="pg-label">{COPY.bomJoinedTitle}</span> {bom.labelMeans}. {bom.key}.
        </p>
      ) : (
        <p className="pg-panel-note" data-bill-of-materials={bom.state}>
          <span className="pg-label">{COPY.bomTitle}</span> {bom.reason}.
        </p>
      )}
      <BomUnmatched lines={bom.unmatched} total={bom.unmatchedTotal} />
      <FileLine row={row} />
    </Panel>
  );
}

function CircuitPanels({
  circuit,
  module,
  base,
}: {
  readonly circuit: Circuit;
  readonly module: ModuleDetail;
  readonly base: string;
}) {
  const rows = new Map(module.files.map((row) => [row.file, row]));
  const { image } = circuit;
  return (
    <>
      <Panel
        title={COPY.schematicOf(circuit.name)}
        aside={<State icon="minus">{COPY.asRecorded}</State>}
      >
        <SchematicViewer
          name={circuit.name}
          source={schematicSourceRoute(base, module.subtask)}
          pictureServed={image.state === "served" && image.kicadVersion !== null}
          picture={
            image.state === "served" && image.kicadVersion !== null ? (
              <figure className="pg-design-sheet">
                {/* Only ever an image: a browser runs no script in an image and loads nothing. */}
                <img
                  className="pg-design-sheet-image"
                  src={schematicImageRoute(base, module.subtask)}
                  alt={COPY.imageAlt(circuit.name)}
                />
                <figcaption className="pg-design-sheet-caption" data-image="served">
                  {COPY.pictureMade(image.kicadVersion)} {COPY.pictureNotOfTheRun}
                </figcaption>
              </figure>
            ) : image.state === "none" ? (
              <p className="pg-design-line" data-image="none">
                {COPY.noImage}
              </p>
            ) : (
              <StateBanner
                kind="error"
                title={image.state === "changed" ? COPY.imageChanged : COPY.imageRefused}
              >
                {image.reason ?? spaced(image.state)}
              </StateBanner>
            )
          }
        />
        {image.state !== "none" && (
          <p className="pg-panel-note pg-figure-line" data-file={image.file} data-image-line>
            {COPY.pictureFile} <Id value={image.file} copy={false} />{" "}
            {image.sha256 !== null && (
              <Id value={image.sha256} short={12} name={`sha256 of ${image.file}`} />
            )}{" "}
            {image.commit !== null && (
              <>
                {COPY.pictureCommit}{" "}
                <Id value={image.commit} short={12} name="the commit the picture was made from" />
              </>
            )}{" "}
            {image.state === "served" && image.sha256 !== null && (
              <Download sha256={image.sha256} file={image.file} />
            )}
          </p>
        )}
        <FileLine row={rows.get(circuit.schematic)} />
      </Panel>
      <RulesCheck circuit={circuit} row={rows.get(circuit.rulesCheck.file)} />
      <NetlistPanel circuit={circuit} row={rows.get(circuit.netlist.file)} />
      <PartsListPanel circuit={circuit} row={rows.get(circuit.partsList.file)} />
    </>
  );
}

function MetCell({ criterion }: { readonly criterion: Criterion }) {
  return (
    <td
      className="pg-design-cell"
      data-met={criterion.met === null ? "as-worded" : String(criterion.met)}
    >
      <State icon="minus">{metWords(criterion.met, criterion.worded)}</State>
    </td>
  );
}

function SimulationPanel({ simulation }: { readonly simulation: Simulation }) {
  const title = COPY.simulationTitle(simulation.file);
  if (simulation.state !== "read")
    return (
      <Panel title={title}>
        <StateBanner kind="error" title={COPY.simulationRefused}>
          {simulation.reason ?? spaced(simulation.state)}
        </StateBanner>
      </Panel>
    );
  return (
    <Panel title={title} aside={<State icon="minus">{COPY.asRecorded}</State>}>
      {simulation.criteriaMean !== null && (
        <p className="pg-panel-note" data-criteria-mean>
          {simulation.criteriaMean}
        </p>
      )}
      <Facts
        facts={[
          ...(simulation.simulator === null
            ? []
            : ([[COPY.simulator, simulation.simulator]] as const)),
          ...(simulation.elfSha256 === null
            ? []
            : ([
                [
                  COPY.simulatedProgram,
                  <Id key="elf" value={simulation.elfSha256} short={12} name="the simulated ELF" />,
                ],
              ] as const)),
        ]}
      />
      {simulation.criteria.length === 0 ? (
        <p className="pg-panel-empty">{COPY.noCriteria}</p>
      ) : (
        <div className="pg-design-scroll">
          <table className="pg-design-table" aria-label={title}>
            <thead>
              <tr>
                <th scope="col">{COPY.criterion}</th>
                <th scope="col">{COPY.met}</th>
                <th scope="col">{COPY.result}</th>
              </tr>
            </thead>
            <tbody>
              {simulation.criteria.map((criterion, index) => (
                <tr key={String(index)} data-criterion={criterion.name}>
                  <th scope="row">{criterion.name.trim() === "" ? COPY.noName : criterion.name}</th>
                  <MetCell criterion={criterion} />
                  <td className="pg-design-cell">
                    {criterion.result}
                    {criterion.resultCut && (
                      <span className="pg-muted" data-result-cut>
                        {" "}
                        {COPY.resultCut}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {simulation.criteriaTotal > simulation.criteria.length && (
        <p className="pg-panel-note">
          {COPY.moreCriteria(simulation.criteria.length, simulation.criteriaTotal)}
        </p>
      )}
    </Panel>
  );
}

function ImageLine({ label, file }: { readonly label: string; readonly file: ImageFile }) {
  return (
    <p className="pg-panel-note pg-figure-line" data-file={file.file} data-image-file>
      {label} <Id value={file.file} copy={false} />{" "}
      <Quantity value={file.size.value} unit={file.size.unit} readable />{" "}
      <Id value={file.sha256} short={12} name={`sha256 of ${file.file}`} />{" "}
      <Download sha256={file.sha256} file={file.file} />
    </p>
  );
}

function FirmwareImagePanel({ image }: { readonly image: FirmwareImage }) {
  if (image.state === "none")
    return (
      <Panel title={COPY.imageTitle}>
        <p className="pg-design-line" data-firmware-image="none">
          {COPY.imageNone}. {COPY.imageNoneBody}
        </p>
      </Panel>
    );
  if (image.state !== "served" || image.elf === null || image.hex === null)
    return (
      <Panel title={COPY.imageTitle}>
        <StateBanner
          kind="error"
          title={image.state === "changed" ? COPY.imageChangedTitle : COPY.imageNotServed}
        >
          <span data-firmware-image={image.state}>{image.reason ?? spaced(image.state)}</span>
        </StateBanner>
      </Panel>
    );
  const differs = image.simulated !== "same";
  return (
    <Panel title={COPY.imageTitle} aside={<State icon="minus">{COPY.imageMade}</State>}>
      <p
        className={differs ? "pg-design-line pg-design-warning" : "pg-design-line"}
        data-firmware-image="served"
        data-simulated={image.simulated ?? "none"}
      >
        {imageWords(image.simulated)}
      </p>
      <ImageLine label={COPY.elfFile} file={image.elf} />
      <ImageLine label={COPY.hexFile} file={image.hex} />
      <Facts
        facts={[
          ...(image.commit === null
            ? []
            : ([
                [
                  COPY.builtFrom,
                  <Id key="commit" value={image.commit} short={12} name="the commit built" />,
                ],
              ] as const)),
          ...(image.environment === null ? [] : ([[COPY.environment, image.environment]] as const)),
          ...(image.toolchain === null
            ? []
            : ([
                [
                  COPY.toolchain,
                  `${image.toolchain.pio}; ${image.toolchain.avrGcc}; ${image.toolchain.platformio.join(", ")}`,
                ],
              ] as const)),
        ]}
      />
    </Panel>
  );
}

function FirmwarePanels({ firmware }: { readonly firmware: Firmware }) {
  return (
    <>
      <Panel title={COPY.firmwareTitle} aside={<State icon="minus">{COPY.notCheckedTitle}</State>}>
        <p className="pg-design-line" data-firmware-note>
          {firmware.note}
        </p>
        {firmware.scope !== null && (
          <p className="pg-panel-note" data-firmware-scope>
            {firmware.scope}
          </p>
        )}
      </Panel>
      <FirmwareImagePanel image={firmware.image} />
      {firmware.simulations.length === 0 ? (
        <Panel title={COPY.firmwareTitle}>
          <p className="pg-panel-empty">{COPY.noSimulation}</p>
        </Panel>
      ) : (
        firmware.simulations.map((one) => <SimulationPanel key={one.file} simulation={one} />)
      )}
    </>
  );
}

function Detail({
  module,
  base,
  run,
  config,
}: {
  readonly module: ModuleDetail;
  readonly base: string;
  readonly run: string;
  readonly config: RunConfig;
}) {
  const source = runSource(config);
  const changed = module.files.filter((row) => row.state === "changed");
  return (
    <article
      className="pg-design"
      aria-label={COPY.moduleOf(module.name)}
      data-source={sourceAttribute(source)}
    >
      <header className="pg-design-head">
        <h2 className="pg-screen-title">{COPY.moduleOf(module.name)}</h2>
        <State icon="minus">{COPY.asRecorded}</State>
        <SourceChip {...source} />
      </header>
      <p className="pg-design-line" data-as-recorded="yes">
        {COPY.notCheckedBody}{" "}
        <a
          className="pg-hit"
          href={hrefFor("orchestration", "gate-checks", new URLSearchParams({ run }))}
        >
          {COPY.openGateChecks}
        </a>
      </p>
      {changed.length > 0 && (
        <StateBanner kind="error" title={COPY.changedTitle}>
          {COPY.changedBody(changed.length)}
        </StateBanner>
      )}
      <Facts
        facts={[
          [COPY.role, module.role],
          [COPY.folder, <Id key="folder" value={module.folder} copy={false} />],
          [
            COPY.merged,
            module.merge === null ? COPY.notMerged : COPY.mergedAt(module.merge.attempt),
          ],
        ]}
      />
      {module.merge !== null && (
        <TechnicalDetails
          summary={COPY.moduleDetails}
          rows={[
            [COPY.mergeCommit, <Id key="merge" value={module.merge.commit} name="merge commit" />],
          ]}
        />
      )}
      {module.parts.map((part) => (
        <PartPanel key={part.part} part={part} files={module.files} run={run} />
      ))}
      {module.circuits.map((circuit) => (
        <CircuitPanels key={circuit.name} circuit={circuit} module={module} base={base} />
      ))}
      {module.firmware !== null && <FirmwarePanels firmware={module.firmware} />}
      <Panel title={COPY.otherFilesTitle}>
        <Files title={COPY.otherFilesTitle} rows={module.files} />
      </Panel>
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
  readonly rows: readonly ModuleRow[];
  readonly base: string;
  readonly run: string;
  readonly config: RunConfig;
  readonly wanted: string | null;
}) {
  const listed = rows.flatMap((row) => (row.kind === "unread" ? [] : [row.subtask]));
  const subtask = listed.find((one) => one === wanted) ?? listed[0] ?? null;
  const detail = useJson(subtask === null ? null : moduleRoute(base, subtask), moduleDetail);
  return (
    <div className="pg-designs">
      <nav className="pg-card pg-panel" aria-label={COPY.listTitle}>
        <h2 className="pg-panel-title">{COPY.listTitle}</h2>
        <ul className="pg-design-rows">
          {rows.map((row, i) => (
            <Row
              key={row.kind === "unread" ? `unread-${String(i)}` : row.subtask}
              row={row}
              run={run}
              chosen={subtask}
            />
          ))}
        </ul>
      </nav>
      {subtask === null ? null : detail.result === null ? (
        <LoadingState reading={COPY.readingModule} />
      ) : !detail.result.ok ? (
        <ErrorState
          title={COPY.moduleError}
          {...detail.result.refusal}
          route={detail.route}
          onRetry={detail.again}
        />
      ) : (
        <DownloadsFrom base={base}>
          <Detail module={detail.result.value} base={base} run={run} config={config} />
        </DownloadsFrom>
      )}
    </div>
  );
}

export default function DesignFiles({ setHeader, query }: ViewProps) {
  const chosen = useChosenRun(query);
  const { runs, config, status, base, label } = chosen;
  const listing = useJson(base === null ? null : designFilesRoute(base), modulesListing);
  const configValue = config?.ok === true ? config.value : undefined;
  const phase = phaseOfResult(status);
  const going = phase === "going";
  useEffect(() => {
    if (runs?.ok === true && runs.value.length === 0)
      setHeader({ title: COPY.title, runState: "none" });
    else if (config?.ok === false || runs?.ok === false || listing.result?.ok === false)
      setHeader({ title: COPY.title, runState: "unread" });
    else if (configValue !== undefined)
      setHeader({
        title: COPY.title,
        source: runSource(configValue),
        gateMode: configValue.gateMode,
        osLayer: configValue.osLayer,
        inProgress: going,
        phase,
        standing: chosen.standing,
        ...(label === undefined ? {} : { run: label }),
      });
  }, [runs, config, configValue, going, phase, chosen.standing, label, setHeader, listing.result]);
  const lede = <p className="pg-screen-lead">{COPY.lede}</p>;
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
        <EmptyState title={COPY.noRunTitle}>{COPY.noRunBody}</EmptyState>
      </div>
    );
  const run = runKey(chosen.chosen);
  let body;
  if (config === null || listing.result === null) body = <LoadingState reading={COPY.readingRun} />;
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
        title={COPY.listError}
        {...listing.result.refusal}
        route={listing.route}
        onRetry={listing.again}
      />
    );
  else if (listing.result.value.length === 0)
    body = (
      <EmptyState title={COPY.noneTitle} icon="package">
        {COPY.noneBody}
      </EmptyState>
    );
  else
    body = (
      <Body
        rows={listing.result.value}
        base={base}
        run={run}
        config={config.value}
        wanted={query.get("module")}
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
    </div>
  );
}
