/**
 * The graph as a table: every part or interface led by its name, its design area, the physics
 * gate's latest word on it, its kind, and the limits it sets and is set by, each named in words.
 * The gate's column shows only when it says something: when the gate judged none of the rows, one
 * sentence says so above the table instead of a grey pill on every row, while a fail or a warn
 * is always shown on its row. Under a filter the rows narrow, but every edge is still resolved
 * over the whole graph, so a node of another design area is never called missing. Each key is
 * the link's hover title; the inspector holds it in its technical details.
 */
import type { NodeRecord } from "../../api/graph";
import { DomainChip } from "../../design/components/data/DomainChip";
import { SourceChip } from "../../design/components/data/SourceChip";
import { type Source, sourceAttribute } from "../../design/components/data/source";
import { Term } from "../../design/components/help/Term";
import { type GateMode, GateOutcome } from "../../design/components/verdict/GateMode";
import { TOGETHER_WORDS } from "../../words/checks";
import { nodeLabel } from "../../words/humanise";
import { type EdgeEnd, edgesOf } from "./edges";
import { type NodeStanding, TOGETHER } from "./verdicts";

/** A node's kind in words: a part, or values two design areas agree on; any other as written. */
export const KIND_WORDS: Readonly<Record<string, string>> = {
  component: "Part",
  interface: "Agreed values",
};

export function kindWords(kind: string): string {
  return KIND_WORDS[kind] ?? kind;
}

/**
 * What the table says once, above it, when the gate's column would say nothing on any row. That
 * the gate does not check a value yet is said only where its own record says so. Where no record
 * names a part, the gate may have read it beside others, so only the record is spoken of.
 */
export const GATE_NOTES = {
  off: "The physics gate was off in this run, so none of these values was checked.",
  unchecked: "The physics gate does not check these values yet.",
  unrecorded: "No check of these values is on record.",
  mixed:
    "The physics gate does not check some of these values yet, and no check of the others is on record.",
} as const;

/** Which of the notes is true of ``nodes``, none of which the gate judged. */
function gateNote(
  nodes: readonly NodeRecord[],
  verdicts: ReadonlyMap<string, NodeStanding>,
  gateMode: GateMode,
): keyof typeof GATE_NOTES {
  if (gateMode === "off") return "off";
  const named = nodes.filter((n) => verdicts.has(n.id)).length;
  if (named === 0) return "unrecorded";
  return named === nodes.length ? "unchecked" : "mixed";
}

/**
 * Whether the gate says anything of any of ``nodes``: a pass, a warn or a fail, not only
 * unchecked, or that it checked one together with others.
 */
export function anyJudged(
  nodes: readonly NodeRecord[],
  verdicts: ReadonlyMap<string, NodeStanding>,
  gateMode: GateMode,
): boolean {
  if (gateMode === "off") return false;
  return nodes.some((n) => {
    const v = verdicts.get(n.id);
    return v !== undefined && (v === TOGETHER || v.verdict !== "unchecked");
  });
}

function EdgeRef({ end, missing }: { readonly end: EdgeEnd; readonly missing: boolean }) {
  return (
    <span className="pg-edge-ref" title={end.id}>
      {missing && end.node === null
        ? `${end.id} (not in the graph)`
        : nodeLabel(end.id, end.node?.domain)}
    </span>
  );
}

export function NodesTable({
  nodes,
  all,
  verdicts,
  gateMode,
  source,
  hrefFor,
}: {
  /** The rows shown: the graph, or the part of it a filter keeps. */
  readonly nodes: readonly NodeRecord[];
  /** The whole graph at this revision, which every edge is resolved against, filtered or not. */
  readonly all: readonly NodeRecord[];
  readonly verdicts: ReadonlyMap<string, NodeStanding>;
  readonly gateMode: GateMode;
  readonly source: Source;
  readonly hrefFor: (id: string) => string;
}) {
  const sorted = [...nodes].sort((a, b) => a.id.localeCompare(b.id));
  const judged = anyJudged(nodes, verdicts, gateMode);
  const note = gateNote(nodes, verdicts, gateMode);
  return (
    <section className="pg-card pg-panel" aria-label="Nodes" data-source={sourceAttribute(source)}>
      {!judged && (
        <p className="pg-panel-note" data-gate-note={note}>
          {GATE_NOTES[note]}
        </p>
      )}
      <div
        className="pg-table-wrap"
        role="region"
        aria-label="Parts and interfaces, as a table"
        tabIndex={0}
      >
        <table className="pg-table" aria-label="Nodes">
          <thead>
            <tr>
              <th scope="col">Part or interface</th>
              <th scope="col">
                <Term term="design-area">Design area</Term>
              </th>
              {judged && (
                <th scope="col">
                  <Term term="physics-gate">Physics gate</Term>
                </th>
              )}
              <th scope="col">Kind</th>
              <th scope="col">Sets a limit on</th>
              <th scope="col">Limited by</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((node) => {
              const edges = edgesOf(node.id, all);
              const found = gateMode === "off" ? undefined : verdicts.get(node.id);
              return (
                <tr key={node.id}>
                  <td>
                    <a className="pg-node-link pg-hit" href={hrefFor(node.id)} title={node.id}>
                      {nodeLabel(node.id, node.domain)}
                    </a>
                  </td>
                  <td>
                    <DomainChip domain={node.domain} />
                  </td>
                  {judged && (
                    <td className={found === TOGETHER ? "pg-wrap" : undefined}>
                      {found === undefined ? (
                        <span className="pg-muted">no check on record</span>
                      ) : found === TOGETHER ? (
                        <span className="pg-node-part">{TOGETHER_WORDS}</span>
                      ) : (
                        <span className="pg-node-verdict">
                          <GateOutcome mode={gateMode} outcome={found.verdict} />
                          {found.partUnchecked && (
                            <span className="pg-node-part">· part unchecked</span>
                          )}
                        </span>
                      )}
                    </td>
                  )}
                  <td>
                    {node.kind === "interface" ? (
                      <Term term="interface">{kindWords(node.kind)}</Term>
                    ) : (
                      kindWords(node.kind)
                    )}
                  </td>
                  <td className="pg-wrap">
                    {edges.constrains.length === 0 ? (
                      <span className="pg-muted">none</span>
                    ) : (
                      edges.constrains.map((e) => <EdgeRef key={e.id} end={e} missing />)
                    )}
                  </td>
                  <td className="pg-wrap">
                    {edges.constrainedBy.length === 0 ? (
                      <span className="pg-muted">none</span>
                    ) : (
                      edges.constrainedBy.map((e) => <EdgeRef key={e.id} end={e} missing={false} />)
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <SourceChip {...source} />
    </section>
  );
}
