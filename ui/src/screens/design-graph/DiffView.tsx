/**
 * The store's change list between two revisions, and each changed part or interface at both,
 * side by side, named in words. The change list is the store's own; the marks on differing rows
 * are a view, and say so: a pair differs when its value or its unit differs as recorded, and no
 * unit is converted. The keys, versions and the journal it was read from are in the technical
 * details.
 */
import type { GraphDiff, NodeRecord } from "../../api/graph";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { type Source, sourceAttribute } from "../../design/components/data/source";
import { EmptyState } from "../../design/components/status/States";
import { nodeLabel, quantityLabel } from "../../words/humanise";
import { quantityRows } from "./compare";
import { TechnicalFold } from "./NodeInspector";

/** The limits a revision of a node sets, each named in words, or "none". */
function limitsWords(node: NodeRecord | null): string {
  const ids = node?.constrains ?? [];
  return ids.length === 0 ? "none" : ids.map((id) => nodeLabel(id)).join(", ");
}

const OPS: Readonly<Record<string, string>> = {
  create: "Created",
  write: "Written",
  rollback: "Rolled back",
};

export function DiffView({ diff, source }: { readonly diff: GraphDiff; readonly source: Source }) {
  const range = `r${String(diff.from)} → r${String(diff.to)}`;
  const domainOf = new Map(
    diff.nodes.flatMap(({ id, before, after }) => {
      const domain = (after ?? before)?.domain;
      return domain === undefined ? [] : [[id, domain] as const];
    }),
  );
  return (
    <section className="pg-card pg-panel" aria-label="Diff" data-source={sourceAttribute(source)}>
      <header className="pg-panel-head">
        <h2 className="pg-panel-title">What changed from {range}</h2>
      </header>
      {diff.changes.length === 0 ? (
        <EmptyState title="Nothing changed between these revisions" />
      ) : (
        <>
          <p className="pg-panel-note">
            Every change between the two revisions, as the run recorded it.
          </p>
          <div className="pg-table-wrap" role="region" aria-label="Change list" tabIndex={0}>
            <table className="pg-table" aria-label="Change list">
              <thead>
                <tr>
                  <th scope="col">Part or interface</th>
                  <th scope="col">What happened</th>
                  <th scope="col">Revision</th>
                </tr>
              </thead>
              <tbody>
                {diff.changes.map((change) => (
                  <tr key={change.revision}>
                    <td title={change.nodeId}>
                      {nodeLabel(change.nodeId, domainOf.get(change.nodeId))}
                    </td>
                    <td>{OPS[change.op] ?? change.op}</td>
                    <td className="mono">r{change.revision}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="pg-panel-note">
            View: rows are marked "differs" where the recorded value or unit differs between the two
            sides. No unit is converted.
          </p>
          {diff.nodes.map(({ id, before, after }) => (
            <section
              key={id}
              className="pg-diff-node"
              aria-label={`Changes to ${nodeLabel(id, domainOf.get(id))}`}
            >
              <h3 className="pg-section-label" title={id}>
                <span>{nodeLabel(id, domainOf.get(id))}</span>
              </h3>
              <div
                className="pg-table-wrap"
                role="region"
                aria-label={`Values of ${nodeLabel(id, domainOf.get(id))} at both revisions`}
                tabIndex={0}
              >
                <table className="pg-table">
                  <thead>
                    <tr>
                      <th scope="col">Value</th>
                      <th scope="col">
                        At r{diff.from}
                        {before === null ? "" : ` (written r${String(before.revision)})`}
                      </th>
                      <th scope="col">
                        At r{diff.to}
                        {after === null ? "" : ` (written r${String(after.revision)})`}
                      </th>
                      <th scope="col">View</th>
                    </tr>
                  </thead>
                  <tbody>
                    {quantityRows(before, after).map((row) => (
                      <tr key={row.name} className={row.differs ? "pg-differs" : undefined}>
                        <td>{quantityLabel(row.name)}</td>
                        <td>
                          {row.before === undefined ? (
                            <span className="pg-muted">absent</span>
                          ) : (
                            <Quantity {...row.before} />
                          )}
                        </td>
                        <td>
                          {row.after === undefined ? (
                            <span className="pg-muted">absent</span>
                          ) : (
                            <Quantity {...row.after} />
                          )}
                        </td>
                        <td>
                          {row.differs ? <span className="pg-differs-mark">differs</span> : ""}
                        </td>
                      </tr>
                    ))}
                    {(before?.constrains.join(",") ?? "") !==
                      (after?.constrains.join(",") ?? "") && (
                      <tr className="pg-differs">
                        <td>Sets a limit on</td>
                        <td>{limitsWords(before)}</td>
                        <td>{limitsWords(after)}</td>
                        <td>
                          <span className="pg-differs-mark">differs</span>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          ))}
        </>
      )}
      <TechnicalFold>
        {diff.changes.length > 0 && (
          <ul className="pg-list" aria-label="Keys and versions">
            {diff.changes.map((change) => (
              <li key={change.revision}>
                <span className="mono">r{change.revision}</span>{" "}
                <Id value={change.nodeId} copy={false} />{" "}
                <span className="mono">version {change.version}</span>
              </li>
            ))}
          </ul>
        )}
        <SourceChip {...{ ...source, id: `${source.id} · journal ${range}` }} />
      </TechnicalFold>
    </section>
  );
}
