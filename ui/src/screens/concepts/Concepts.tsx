/**
 * Concepts: sets of concept alternatives, shown side by side. The list of sets the server's one
 * folder holds; and, for the set the address names, its alternatives in columns: how each call
 * ended, the modules by role, the interfaces, a grid of which module criteria each plan says
 * contribute to each system requirement (or the record's own "not shown"), and the tokens and
 * list-price cost as recorded.
 *
 * Everything here is read-only and nothing here decides: the screen has no control that picks an
 * alternative, ranks one or starts a run, and it reads two routes, both reads. A label saying
 * so is drawn in every state. No figure is computed here but a count of listed things; every
 * quantity is the record's own value with its unit.
 */
import { type ReactNode, useEffect } from "react";

import {
  type Alternative,
  type AlternativeStatus,
  type ConceptSet,
  CONCEPTS_ROUTE,
  conceptListing,
  conceptSet,
  conceptSetRoute,
  isSetName,
  NO_CONCEPTS,
  type SetRow,
} from "../../api/concepts";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { sourceAttribute } from "../../design/components/data/source";
import { Icon } from "../../design/components/icons/Icon";
import { DataTable, type DataTableColumn } from "../../design/components/layout/DataTable";
import { EmptyState, ErrorState, LoadingState } from "../../design/components/status/States";
import { StatusTag } from "../../design/components/status/StatusTag";
import type { Quantity as QuantityPair } from "../../design/quantity";
import type { ViewProps } from "../../shell/header";
import { hrefFor } from "../../shell/route";
import { countOf } from "../../words/count";
import { useJson } from "../common/read";
import {
  alternativeTitle,
  causeWords,
  CONCEPTS_COPY,
  consumersWords,
  differsWords,
  factsWords,
  interfaceWords,
  progressWords,
  STATUS_KIND,
} from "./words";
import "./concepts.css";

export const AREA = "concept";
export const SLUG = "alternatives";

/** This screen's address showing the set ``name``, or the list alone. */
export function setHref(name: string | null): string {
  return hrefFor(AREA, SLUG, name === null ? undefined : new URLSearchParams({ set: name }));
}

/** The label every state of this screen carries. */
export function ConceptsLabel() {
  return (
    <div className="pg-banner pg-banner-queued pg-concepts-label" role="note">
      <Icon name="eye" />
      <span className="pg-banner-title">{CONCEPTS_COPY.label}</span>
      <details className="pg-details">
        <summary>{CONCEPTS_COPY.why}</summary>
        <span className="pg-banner-body">{CONCEPTS_COPY.labelBody}</span>
      </details>
    </div>
  );
}

/** How each call of a set ended, in the order the calls were made. */
function Calls({ statuses }: { readonly statuses: readonly AlternativeStatus[] }) {
  return (
    <span className="pg-concepts-calls">
      {statuses.map((status, at) => (
        <StatusTag key={at} status={STATUS_KIND[status]} />
      ))}
    </span>
  );
}

export function SetsTable({
  rows,
  selected,
}: {
  readonly rows: readonly SetRow[];
  readonly selected: string | null;
}) {
  return (
    <section className="pg-card pg-panel" aria-label={CONCEPTS_COPY.sets}>
      <h2 className="pg-panel-title">{CONCEPTS_COPY.sets}</h2>
      <DataTable
        label={CONCEPTS_COPY.sets}
        rows={rows}
        rowKey={(row) => row.name}
        selectedKey={selected}
        columns={[
          {
            key: "set",
            label: "Set",
            wrap: true,
            render: (row) => (
              <span className="pg-concepts-set">
                <span className="pg-concepts-name">{row.name}</span>
                {row.kind === "refused" ? (
                  <span className="pg-concepts-refused">
                    {CONCEPTS_COPY.setError}: {row.reason}
                  </span>
                ) : (
                  <span className="pg-panel-note">
                    {progressWords(
                      Number(row.asked.value),
                      Number(row.calls.value),
                      row.stoppedOn,
                      row.statuses !== null,
                    )}
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "calls",
            label: "How each call ended",
            wrap: true,
            render: (row) =>
              row.kind !== "read" ? null : row.statuses === null ? (
                <span className="pg-concepts-stopped">{CONCEPTS_COPY.stopped}</span>
              ) : (
                <Calls statuses={row.statuses} />
              ),
          },
          {
            key: "model",
            label: "Model asked for",
            render: (row) => (row.kind === "read" ? <Id value={row.model} copy={false} /> : null),
          },
          {
            key: "open",
            label: "Open",
            render: (row) =>
              row.kind === "read" ? (
                <a className="pg-hit pg-concepts-open" href={setHref(row.name)}>
                  Open<span className="pg-visually-hidden"> {row.name}</span>
                </a>
              ) : null,
          },
        ]}
      />
    </section>
  );
}

/** One row of the comparison: something the record states of every alternative. */
interface Aspect {
  readonly key: string;
  readonly label: string;
  readonly render: (alternative: Alternative) => ReactNode;
}

function NoPlan() {
  return <span className="pg-panel-note">{CONCEPTS_COPY.noPlan}</span>;
}

function Names({ names, empty }: { readonly names: readonly string[]; readonly empty: string }) {
  if (names.length === 0) return <span className="pg-panel-note">{empty}</span>;
  return (
    <ul className="pg-concepts-list">
      {names.map((name) => (
        <li key={name}>{name}</li>
      ))}
    </ul>
  );
}

function aspects(set: ConceptSet): readonly Aspect[] {
  const source = sourceAttribute({ id: set.setId, commit: set.commit });
  const figure = (pair: QuantityPair) => (
    <span data-source={source}>
      <Quantity value={pair.value} unit={pair.unit} />
    </span>
  );
  return [
    {
      key: "ended",
      label: "How the call ended",
      render: (a) => (
        <span className="pg-concepts-cell">
          <StatusTag status={STATUS_KIND[a.status]} />
          {a.failed !== null && (
            <>
              <span>
                <span title={a.failed.cause}>{causeWords(a.failed.cause)}</span>
              </span>
              <span className="pg-panel-note">{CONCEPTS_COPY.detailNote}</span>
              <span className="pg-concepts-detail">{a.failed.detail}</span>
            </>
          )}
          {a.status === "withheld" && (
            <span className="pg-panel-note">{CONCEPTS_COPY.withheld}</span>
          )}
        </span>
      ),
    },
    ...set.roles.map((role): Aspect => ({
      key: `role-${role}`,
      label: `Modules, ${role}`,
      render: (a) =>
        a.proposed === null ? (
          <NoPlan />
        ) : (
          <Names
            names={a.proposed.modulesByRole.find(([name]) => name === role)?.[1] ?? []}
            empty={CONCEPTS_COPY.noModule}
          />
        ),
    })),
    {
      key: "interfaces",
      label: "Interfaces",
      render: (a) =>
        a.proposed === null ? (
          <NoPlan />
        ) : a.proposed.interfaces.length === 0 ? (
          <span className="pg-panel-note">{CONCEPTS_COPY.noInterfaces}</span>
        ) : (
          <ul className="pg-concepts-list">
            {a.proposed.interfaces.map((face) => (
              <li key={face.id}>
                <Id value={face.id} copy={false} />
                <span className="pg-panel-note">
                  {interfaceWords(face.ownerRole, Number(face.quantities.value))};{" "}
                  {consumersWords(face.consumers)}
                </span>
              </li>
            ))}
          </ul>
        ),
    },
    {
      key: "size",
      label: "Size of the plan",
      render: (a) => (a.proposed === null ? <NoPlan /> : factsWords(a.proposed.facts)),
    },
    {
      key: "tokens",
      label: "Tokens",
      render: (a) => (
        <dl className="pg-concepts-tokens">
          <dt>Total</dt>
          <dd>{figure(a.tokens.total)}</dd>
          <dt>Input</dt>
          <dd>{figure(a.tokens.input)}</dd>
          <dt>Output</dt>
          <dd>{figure(a.tokens.output)}</dd>
          <dt>Read from cache</dt>
          <dd>{figure(a.tokens.cacheRead)}</dd>
          <dt>Written to cache</dt>
          <dd>{figure(a.tokens.cacheCreation)}</dd>
        </dl>
      ),
    },
    {
      key: "cost",
      label: "Cost at list price",
      render: (a) =>
        a.cost.state === "reported" ? (
          <span className="pg-concepts-cell">
            {figure(a.cost.amount)}
            <span className="pg-panel-note">{CONCEPTS_COPY.costNote}</span>
          </span>
        ) : (
          <span className="pg-panel-note">{CONCEPTS_COPY.costNotReported}</span>
        ),
    },
    {
      key: "turns",
      label: "Turns",
      render: (a) => countOf(Number(a.turns.value), "turn"),
    },
    {
      key: "answered",
      label: "Model that answered",
      render: (a) =>
        a.answeredBy === null ? (
          <span className="pg-panel-note">No model named</span>
        ) : (
          <Id value={a.answeredBy} copy={false} />
        ),
    },
    {
      key: "differs",
      label: "Asked to differ from",
      render: (a) => differsWords(a.differsFrom),
    },
    {
      key: "digest",
      label: "Digest of the plan",
      render: (a) =>
        a.proposed === null ? (
          <NoPlan />
        ) : (
          <details className="pg-details">
            <summary>{CONCEPTS_COPY.technical}</summary>
            <Id
              value={a.proposed.planSha256}
              copy={false}
              short={12}
              name={`digest of alternative ${String(a.index)}'s plan`}
            />
          </details>
        ),
    },
  ];
}

function alternativeColumns<Row>(
  set: ConceptSet,
  render: (row: Row, alternative: Alternative) => ReactNode,
): readonly DataTableColumn<Row>[] {
  return set.alternatives.map((alternative) => ({
    key: `alternative-${String(alternative.index)}`,
    label: alternativeTitle(alternative.index),
    wrap: true,
    render: (row: Row) => render(row, alternative),
  }));
}

/** The alternatives in columns, one row per thing the record states of each. */
export function Comparison({ set }: { readonly set: ConceptSet }) {
  return (
    <section className="pg-card pg-panel" aria-label={CONCEPTS_COPY.comparison}>
      <h2 className="pg-panel-title">{CONCEPTS_COPY.comparison}</h2>
      <DataTable<Aspect>
        label={CONCEPTS_COPY.comparison}
        rows={aspects(set)}
        rowKey={(aspect) => aspect.key}
        columns={[
          {
            key: "aspect",
            label: "What the record states",
            wrap: true,
            render: (aspect) => <span className="pg-concepts-aspect">{aspect.label}</span>,
          },
          ...alternativeColumns<Aspect>(set, (aspect, alternative) => aspect.render(alternative)),
        ]}
      />
    </section>
  );
}

/** Every system requirement any plan of the set lists, in the order first met. */
function requirements(set: ConceptSet): readonly string[] {
  const found: string[] = [];
  for (const alternative of set.alternatives) {
    const coverage = alternative.proposed?.coverage;
    if (coverage?.state !== "shown") continue;
    for (const row of coverage.requirements)
      if (!found.includes(row.requirement)) found.push(row.requirement);
  }
  return found;
}

function CoverageCell({
  requirement,
  alternative,
}: {
  readonly requirement: string;
  readonly alternative: Alternative;
}) {
  if (alternative.proposed === null) return <NoPlan />;
  const coverage = alternative.proposed.coverage;
  if (coverage.state !== "shown") return <span className="pg-panel-note">Not shown</span>;
  const row = coverage.requirements.find((one) => one.requirement === requirement);
  if (row === undefined) return <span className="pg-panel-note">{CONCEPTS_COPY.notListed}</span>;
  return (
    <ul className="pg-concepts-list">
      {row.contributing.map((c) => (
        <li key={`${c.module}/${c.criterion}`}>
          {c.module}, criterion {c.criterion}
        </li>
      ))}
    </ul>
  );
}

/**
 * The grid of requirements by alternatives, or the record's own "not shown" where no plan of the
 * set states any coverage.
 */
export function CoverageGrid({ set }: { readonly set: ConceptSet }) {
  const shown = set.alternatives.some((a) => a.proposed?.coverage.state === "shown");
  return (
    <section className="pg-card pg-panel" aria-label={CONCEPTS_COPY.coverage}>
      <h2 className="pg-panel-title">{CONCEPTS_COPY.coverage}</h2>
      {shown ? (
        <>
          <p className="pg-panel-note pg-concepts-note">{CONCEPTS_COPY.coverageNote}</p>
          <DataTable<string>
            label={CONCEPTS_COPY.coverage}
            rows={requirements(set)}
            rowKey={(requirement) => requirement}
            columns={[
              {
                key: "requirement",
                label: "System requirement",
                render: (requirement) => (
                  <span className="pg-concepts-aspect">Requirement {requirement}</span>
                ),
              },
              ...alternativeColumns<string>(set, (requirement, alternative) => (
                <CoverageCell requirement={requirement} alternative={alternative} />
              )),
            ]}
          />
        </>
      ) : (
        <p className="pg-panel-empty pg-concepts-not-shown">
          {set.alternatives.some((a) => a.proposed !== null)
            ? CONCEPTS_COPY.coverageNotShown
            : "Not shown. No call of this set recorded a plan."}
        </p>
      )}
    </section>
  );
}

/** What the set was made from, as its record names it. */
export function SetHead({ set }: { readonly set: ConceptSet }) {
  return (
    <section className="pg-card pg-panel" aria-label={`Set ${set.name}`}>
      <h2 className="pg-panel-title">{set.name}</h2>
      <p className="pg-concepts-progress">
        {progressWords(Number(set.asked.value), Number(set.calls.value), set.stoppedOn, set.shown)}
      </p>
      <dl className="pg-facts">
        <dt>Design areas</dt>
        <dd>{set.roles.join(", ")}</dd>
        <dt>Plans list parts</dt>
        <dd>{set.parts ? "Yes" : "No"}</dd>
      </dl>
      <details className="pg-details pg-technical">
        <summary>{CONCEPTS_COPY.technical}</summary>
        <dl className="pg-facts">
          <dt>Model asked for</dt>
          <dd>
            <Id value={set.model} copy={false} />
          </dd>
          <dt>Brief</dt>
          <dd>
            <Id value={set.briefSha256} copy={false} short={12} name="digest of the brief" />
          </dd>
          <dt>Made from</dt>
          <dd>
            {set.commit === null ? (
              "No checkout recorded"
            ) : (
              <Id value={set.commit} copy={false} short={12} name="commit" />
            )}
          </dd>
          <dt>Binary version</dt>
          <dd>
            <Id value={set.claudeVersion} copy={false} />
          </dd>
          <dt>Seed</dt>
          <dd>
            <Id value={String(set.seed)} copy={false} />
            <span className="pg-panel-note pg-concepts-seed">{set.seedMeaning}</span>
          </dd>
        </dl>
      </details>
    </section>
  );
}

/** In place of the alternatives of a set that stopped on marked material: none is shown. */
export function StoppedSet() {
  return (
    <p className="pg-banner pg-banner-queued pg-concepts-label" role="note">
      <Icon name="lock" />
      <span className="pg-banner-title">{CONCEPTS_COPY.stopped}</span>
      <span className="pg-banner-body">{CONCEPTS_COPY.stoppedBody}</span>
    </p>
  );
}

const TITLE = "Concepts";

function OneSet({
  name,
  setHeader,
}: {
  readonly name: string;
  readonly setHeader: ViewProps["setHeader"];
}) {
  const read = useJson(conceptSetRoute(name), conceptSet);
  const value = read.result?.ok === true ? read.result.value : null;
  const id = value?.setId ?? null;
  const commit = value?.commit ?? null;
  // The top bar names the record the figures below come from, while a set is shown.
  useEffect(() => {
    setHeader(id === null ? { title: TITLE } : { title: TITLE, source: { id, commit } });
    return () => {
      setHeader({ title: TITLE });
    };
  }, [setHeader, id, commit]);
  if (read.result === null) return <LoadingState reading={name} />;
  if (!read.result.ok)
    return (
      <ErrorState
        title={CONCEPTS_COPY.setError}
        {...read.result.refusal}
        route={read.route}
        onRetry={read.again}
      />
    );
  return (
    <>
      <SetHead set={read.result.value} />
      {read.result.value.shown ? (
        <>
          <Comparison set={read.result.value} />
          <CoverageGrid set={read.result.value} />
        </>
      ) : (
        <StoppedSet />
      )}
    </>
  );
}

export default function Concepts({ setHeader, query }: ViewProps) {
  const selected = query.get("set");
  useEffect(() => {
    setHeader({ title: TITLE });
  }, [setHeader]);
  const read = useJson(CONCEPTS_ROUTE, conceptListing);
  const head = (
    <>
      <ConceptsLabel />
      <p className="pg-screen-lead">{CONCEPTS_COPY.lede}</p>
    </>
  );
  if (read.result === null)
    return (
      <div className="pg-screen pg-concepts">
        {head}
        <LoadingState reading={CONCEPTS_COPY.reading} />
      </div>
    );
  if (!read.result.ok) {
    const { refusal } = read.result;
    return (
      <div className="pg-screen pg-concepts">
        {head}
        {refusal.status === 404 && refusal.error === NO_CONCEPTS ? (
          <EmptyState title={CONCEPTS_COPY.noFolderTitle} icon="git-compare-arrows">
            <details className="pg-details">
              <summary>{CONCEPTS_COPY.why}</summary>
              {CONCEPTS_COPY.noFolder}
            </details>
          </EmptyState>
        ) : (
          <ErrorState
            title={CONCEPTS_COPY.listError}
            {...refusal}
            route={read.route}
            onRetry={read.again}
          />
        )}
      </div>
    );
  }
  const rows = read.result.value;
  return (
    <div className="pg-screen pg-concepts">
      {head}
      {rows.length === 0 ? (
        <EmptyState title={CONCEPTS_COPY.noSetsTitle} icon="git-compare-arrows">
          <details className="pg-details">
            <summary>{CONCEPTS_COPY.why}</summary>
            {CONCEPTS_COPY.noSets}
          </details>
        </EmptyState>
      ) : (
        <SetsTable rows={rows} selected={selected} />
      )}
      {selected !== null &&
        (isSetName(selected) ? (
          <OneSet key={selected} name={selected} setHeader={setHeader} />
        ) : (
          <EmptyState title={CONCEPTS_COPY.notASet} icon="git-compare-arrows" />
        ))}
    </div>
  );
}
