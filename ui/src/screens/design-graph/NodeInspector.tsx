/**
 * One part or interface: its name, its design area and, when it says something, the physics
 * gate's latest word on it; every value named in words with its figure, who set it and from what
 * behind a closed "Why this value?" fold; the gate's latest checks of it, unchecked after the
 * separator; the limits it sets and is set by; and its history from the journal, each revision
 * with who wrote it and a link to what changed. Its key and the checks' ids are in the technical
 * details, last.
 */
import type { ReactNode } from "react";

import type { Result } from "../../api/client";
import type { NodeGate, NodeHistory, NodeRecord, SeriesRef, Writer } from "../../api/graph";
import type { RunConfig } from "../../api/records";
import type { GateCheck } from "../../api/run";
import { DomainChip } from "../../design/components/data/DomainChip";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { type Source, sourceAttribute } from "../../design/components/data/source";
import { GLOSSARY, type TermKey } from "../../design/components/help/glossary";
import { Term } from "../../design/components/help/Term";
import { Inspector, InspectorSection } from "../../design/components/layout/Inspector";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import { GateOutcome } from "../../design/components/verdict/GateMode";
import { VerdictBadge } from "../../design/components/verdict/VerdictBadge";
import { type Actor, agentOf, STATED_BY, writerActor } from "../../words/actors";
import { LEFT_OPEN_SENTENCE, TOGETHER_WORDS } from "../../words/checks";
import { nodeLabel, quantityLabel } from "../../words/humanise";
import { termForNode, termForQuantity } from "../../words/terms";
import { ActorTag } from "../common/ActorTag";
import { CheckName, checkId } from "../common/checks";
import { type EdgeEnd, edgesOf } from "./edges";
import { GATE_NOTES } from "./NodesTable";
import { checksOf, LEFT_OPEN, nodeVerdicts, noVerdict, TOGETHER } from "./verdicts";

/** The attempt that wrote the node's current revision, or ``null`` (no attempt, unread). */
export function currentAttempt(
  history: Result<NodeHistory> | null,
  node: NodeRecord,
): { readonly subtask: string; readonly attempt: number } | null {
  if (history === null || !history.ok) return null;
  const entry = history.value.history.find((e) => e.revision === node.revision);
  const writer = entry?.writtenBy ?? null;
  return typeof writer === "string" ? null : writer;
}

/** A label with its glossary hover, when a line explains it; the label alone otherwise. */
export function Termed({ term, label }: { readonly term: TermKey | null; readonly label: string }) {
  return term === null ? <>{label}</> : <Term term={term}>{label}</Term>;
}

/** Ids, keys and source chips, in a fold closed by default, placed last. */
export function TechnicalFold({ children }: { readonly children: ReactNode }) {
  return (
    <details className="pg-details pg-technical">
      <summary>Technical details</summary>
      {children}
    </details>
  );
}

function sentenceCase(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** Who wrote a revision of a node, from the journal's writer and the run's roles. */
function historyActor(writer: Writer, node: NodeRecord, config: RunConfig): Actor | null {
  if (writer === null || writer === "person" || writer === "rule") return null;
  if (writer === "decomposition") return writerActor("decomposition", config);
  return agentOf(node.owner, config.roleModels[node.owner]);
}

function Edge({
  end,
  arrow,
  href,
}: {
  readonly end: EdgeEnd;
  readonly arrow: "→" | "←";
  readonly href: (id: string) => string;
}) {
  return (
    <li className="pg-list-row">
      {end.node === null ? (
        <span className="pg-list-row-main" title={end.id}>
          <span>
            {arrow} {end.id}: not in the graph at this revision
          </span>
        </span>
      ) : (
        <a className="pg-list-row-main pg-hit" href={href(end.id)} title={end.id}>
          <span>
            {arrow} {nodeLabel(end.id, end.node.domain)}
          </span>
        </a>
      )}
      {end.node !== null && <DomainChip domain={end.node.domain} />}
    </li>
  );
}

export function NodeInspector({
  node,
  nodes,
  checks,
  judged: judgedBy,
  releaseChecks,
  leftOpen,
  config,
  history,
  historyRoute,
  onHistoryAgain,
  source,
  runLabel,
  diffHref,
  nodeHref,
  recordHref,
  itemHref,
}: {
  readonly node: NodeRecord;
  readonly nodes: readonly NodeRecord[];
  readonly checks: readonly GateCheck[];
  /** The gate call that judged each node as the graph shown holds it, where it is known. */
  readonly judged?: ReadonlyMap<string, NodeGate>;
  /** The gate's checks at the parts' release, of the values stated for them. */
  readonly releaseChecks?: readonly GateCheck[];
  /** The parts whose stated values that check left in doubt. */
  readonly leftOpen?: ReadonlySet<string>;
  readonly config: RunConfig;
  readonly history: Result<NodeHistory> | null;
  readonly historyRoute: string | null;
  readonly onHistoryAgain: () => void;
  readonly source: Source;
  readonly runLabel: string;
  readonly diffHref: (from: number, to: number) => string;
  readonly nodeHref: (id: string) => string;
  /** Where the record a quantity was read off is shown, for the attempt that wrote the node. */
  readonly recordHref?: (
    writer: { readonly subtask: string; readonly attempt: number },
    series: SeriesRef,
  ) => string;
  /** Where the queue item a person stated a value on is shown. */
  readonly itemHref?: (itemId: string) => string;
}) {
  const edges = edgesOf(node.id, nodes);
  const found =
    config.gateMode === "off"
      ? undefined
      : nodeVerdicts(checks, judgedBy, releaseChecks, leftOpen).get(node.id);
  const own = checksOf(node.id, checks, judgedBy, releaseChecks, leftOpen);
  const latest = noVerdict(own) ? [] : own;
  const judged = latest.filter((c) => c.outcome !== "unchecked");
  const unchecked = latest.filter((c) => c.outcome === "unchecked");
  const writer = currentAttempt(history, node);
  const nodeTerm = termForNode(node.id);
  return (
    <Inspector
      label="Node inspector"
      crumbs={[runLabel, "Design graph"]}
      title={nodeLabel(node.id, node.domain)}
      badges={
        <>
          <DomainChip domain={node.domain} />
          {nodeTerm !== null && <Term term={nodeTerm}>{GLOSSARY[nodeTerm].term}</Term>}
          {node.kind === "interface" && <Term term="interface">Agreed values</Term>}
          {found !== undefined && !noVerdict(found) && found.verdict !== "unchecked" && (
            <span className="pg-node-verdict">
              <GateOutcome mode={config.gateMode} outcome={found.verdict} />
              {found.partUnchecked && <span className="pg-node-part">· part unchecked</span>}
            </span>
          )}
        </>
      }
    >
      <div data-source={sourceAttribute(source)}>
        <InspectorSection label="Quantities">
          {node.quantities.length === 0 ? (
            <p className="pg-muted">No values are recorded here.</p>
          ) : (
            <ul className="pg-list">
              {node.quantities.map(([name, q]) => {
                const recorded = node.provenance[name];
                const by = writerActor(recorded?.writtenBy ?? null, config);
                return (
                  <li key={name} className="pg-quantity-row">
                    <span className="pg-list-row">
                      <span className="pg-list-row-main">
                        <span>
                          <Termed term={termForQuantity(name)} label={quantityLabel(name)} />
                        </span>
                      </span>
                      <Quantity {...q} />
                    </span>
                    <details className="pg-details pg-why">
                      <summary>Why this value?</summary>
                      {recorded?.declared === undefined ? (
                        <span className="pg-set-by">
                          Set by{" "}
                          {by === null ? (
                            <span>no writer recorded</span>
                          ) : (
                            <ActorTag actor={by} size="sm" />
                          )}
                          {recorded?.source !== null && recorded?.source !== undefined && (
                            <span className="pg-panel-note"> · from {recorded.source}</span>
                          )}
                        </span>
                      ) : recorded.declared === "unread" ? (
                        <span className="pg-set-by">
                          Set by a person, whose name could not be read from the record
                        </span>
                      ) : (
                        <span className="pg-set-by">
                          Stated by {recorded.declared.operator}
                          {itemHref !== undefined && (
                            <>
                              {" · "}
                              <a className="pg-hit" href={itemHref(recorded.declared.itemId)}>
                                Open the queue item
                              </a>
                            </>
                          )}
                        </span>
                      )}
                      <span className="pg-why-ids">
                        <Id value={name} copy={false} />
                        <SourceChip {...source} compact />
                      </span>
                    </details>
                    {recorded?.series !== null &&
                      recorded?.series !== undefined &&
                      writer !== null &&
                      recordHref !== undefined && (
                        <a
                          className="pg-hit pg-record-link"
                          href={recordHref(writer, recorded.series)}
                        >
                          Show the record it was read off
                        </a>
                      )}
                  </li>
                );
              })}
            </ul>
          )}
        </InspectorSection>
        <InspectorSection label="Physics gate checks">
          {config.gateMode === "off" ? (
            <p className="pg-muted">The physics gate was off in this run.</p>
          ) : own === TOGETHER ? (
            <p data-gate-note="together">{sentenceCase(TOGETHER_WORDS)}.</p>
          ) : own === LEFT_OPEN ? (
            <p data-gate-note="left-open">{LEFT_OPEN_SENTENCE}</p>
          ) : latest.length === 0 ? (
            <p className="pg-muted" data-gate-note="unrecorded">
              {GATE_NOTES.unrecorded}
            </p>
          ) : (
            <>
              <ul className="pg-list">
                {judged.map((c, i) => (
                  <li key={`j${String(i)}`} className="pg-list-row">
                    <span className="pg-list-row-main">
                      <CheckName check={c} />
                    </span>
                    <GateOutcome mode={c.mode} outcome={c.outcome} />
                  </li>
                ))}
              </ul>
              {unchecked.length > 0 && (
                <>
                  <hr className="pg-sep" />
                  <ul className="pg-list" aria-label="Unchecked">
                    {unchecked.map((c, i) => (
                      <li key={`u${String(i)}`} className="pg-list-row">
                        <span className="pg-list-row-main">
                          <CheckName check={c} />
                          <details className="pg-details">
                            <summary>Why not checked?</summary>
                            <span className="pg-panel-note">{c.message}</span>
                          </details>
                        </span>
                        <VerdictBadge verdict="unchecked" />
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </>
          )}
        </InspectorSection>
        <InspectorSection label="Sets a limit on">
          {edges.constrains.length === 0 ? (
            <p className="pg-muted">It sets no limit on another part.</p>
          ) : (
            <ul className="pg-list">
              {edges.constrains.map((end) => (
                <Edge key={end.id} end={end} arrow="→" href={nodeHref} />
              ))}
            </ul>
          )}
        </InspectorSection>
        <InspectorSection label="Limited by">
          {edges.constrainedBy.length === 0 ? (
            <p className="pg-muted">Nothing else sets a limit on it.</p>
          ) : (
            <ul className="pg-list">
              {edges.constrainedBy.map((end) => (
                <Edge key={end.id} end={end} arrow="←" href={nodeHref} />
              ))}
            </ul>
          )}
        </InspectorSection>
        <InspectorSection label="History">
          {history === null ? (
            <LoadingState reading="the node's history" rows={1} />
          ) : !history.ok ? (
            <ErrorState
              title="The node's history could not be read"
              {...history.refusal}
              route={historyRoute}
              onRetry={onHistoryAgain}
            />
          ) : (
            <ol className="pg-list">
              {[...history.value.history].reverse().map((entry, index, newestFirst) => {
                const earlier = newestFirst[index + 1];
                const by = historyActor(entry.writtenBy, node, config);
                return (
                  <li key={entry.revision} className="pg-list-row pg-history-entry">
                    <span className="pg-list-row-main">
                      <span>
                        {entry.op === "create"
                          ? "Created"
                          : entry.op === "rollback"
                            ? "Rolled back"
                            : "Changed"}{" "}
                        at revision r{entry.revision}
                        {entry.writtenBy !== null && typeof entry.writtenBy !== "string"
                          ? `, by try ${String(entry.writtenBy.attempt)}`
                          : ""}
                      </span>
                      {entry.writtenBy === "person" || entry.writtenBy === "rule" ? (
                        <span className="pg-panel-note">{STATED_BY[entry.writtenBy]}</span>
                      ) : by === null ? (
                        <span className="pg-panel-note">no write recorded in the run's log</span>
                      ) : (
                        <ActorTag actor={by} size="sm" />
                      )}
                    </span>
                    {earlier === undefined ? (
                      <span className="pg-panel-note">first revision</span>
                    ) : (
                      <a className="pg-hit" href={diffHref(earlier.revision, entry.revision)}>
                        What changed r{earlier.revision} → r{entry.revision}
                      </a>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </InspectorSection>
        <TechnicalFold>
          <dl className="pg-facts">
            <dt>Key</dt>
            <dd>
              <Id value={node.id} />
            </dd>
            {latest.length > 0 && (
              <>
                <dt>Checks</dt>
                <dd>
                  <ul className="pg-list">
                    {latest.map((c, i) => (
                      <li key={`t${String(i)}`}>
                        <Id value={checkId(c)} copy={false} />
                      </li>
                    ))}
                  </ul>
                </dd>
              </>
            )}
          </dl>
        </TechnicalFold>
      </div>
    </Inspector>
  );
}
