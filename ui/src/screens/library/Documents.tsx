/**
 * One kind of library file, a row per role: its label first, with a tag beside it only when its
 * state says something (a file changed after its approval in red, an earlier approved version in
 * plain ink), the role, and when and by whom it was approved. A file that matches its newest
 * approval says nothing more. Its path and fingerprint are in the inspector's technical details.
 * A file the server could not read keeps its row, with the reason as a sentence.
 */
import type { LibraryDocument } from "../../api/library";
import { DataTable } from "../../design/components/layout/DataTable";
import { EmptyState } from "../../design/components/status/States";
import { StatusTag } from "../../design/components/status/StatusTag";
import { documentErrorWords, documentLabel, LIBRARY_COPY } from "../../words/library";
import { PromotedAt, PromotedBy, RoleTag, StateFlag } from "./parts";

const key = (d: LibraryDocument) => `${d.kind}/${d.role}`;

export function DocumentsTable({
  label,
  documents,
  empty,
  hrefOpen,
  selected,
}: {
  /** The table's name: "Standards" or "Skills". */
  readonly label: string;
  readonly documents: readonly LibraryDocument[];
  /** What is said when the library holds none. */
  readonly empty: string;
  readonly hrefOpen: (doc: LibraryDocument) => string;
  /** The ``kind/role`` open in the inspector, if any. */
  readonly selected: string | null;
}) {
  if (documents.length === 0) return <EmptyState title={empty} icon="library" />;
  return (
    <DataTable
      label={label}
      rows={documents}
      rowKey={key}
      selectedKey={selected}
      columns={[
        {
          key: "document",
          label: "Document",
          wrap: true,
          render: (d) => (
            <span className="pg-lib-doc">
              <span className="pg-lib-head">
                <span className="pg-lib-label">{documentLabel(d.kind, d.role)}</span>
                {d.error === null && <StateFlag state={d.state} newer={d.newer} />}
              </span>
              {d.error !== null && (
                <span className="pg-lib-row-error">
                  <StatusTag status="refused" />
                  <span>{documentErrorWords(d.error)}</span>
                </span>
              )}
            </span>
          ),
        },
        { key: "role", label: "Role", render: (d) => <RoleTag role={d.role} /> },
        {
          key: "promoted",
          label: LIBRARY_COPY.approved,
          render: (d) => (d.error === null ? <PromotedAt line={d.promotion} /> : null),
        },
        {
          key: "by",
          label: LIBRARY_COPY.approvedBy,
          render: (d) => (d.error === null ? <PromotedBy line={d.promotion} /> : null),
        },
        {
          key: "open",
          label: "Open",
          render: (d) =>
            d.error === null ? (
              <a className="pg-hit pg-lib-open" href={hrefOpen(d)}>
                Open<span className="pg-visually-hidden"> {documentLabel(d.kind, d.role)}</span>
              </a>
            ) : null,
        },
      ]}
    />
  );
}
