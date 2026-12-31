/**
 * One library file in the inspector: its label, a red sentence first when the file changed after
 * its approval, or a plain one when it is an earlier approved version, its text shown as text
 * (never rendered as markup), and every approval line naming it in log order, the one that wrote
 * these bytes marked. Its path, size and digest with the file as its source, and each line's
 * digest (or that it has none), are in the technical details.
 */
import { fileRoute, type LibraryFile, libraryFile, type PromotionLine } from "../../api/library";
import { Id } from "../../design/components/data/Id";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { sourceAttribute } from "../../design/components/data/source";
import { Inspector, InspectorSection } from "../../design/components/layout/Inspector";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import { StatusTag } from "../../design/components/status/StatusTag";
import { documentLabel, earlierVersionWords, LIBRARY_COPY } from "../../words/library";
import { useJson } from "../common/read";
import {
  PromotedAt,
  PromotedBy,
  RoleTag,
  ShortDigest,
  StateFlag,
  Technical,
  useFocusOnOpen,
} from "./parts";

export function DocumentInspector({
  kind,
  role,
}: {
  readonly kind: string;
  readonly role: string;
}) {
  const read = useJson(fileRoute(kind, role), libraryFile);
  const label = documentLabel(kind, role);
  const focus = useFocusOnOpen(`${kind}/${role}`);
  const file = read.result?.ok === true ? read.result.value : null;
  return (
    <Inspector
      label="Library file"
      crumbs={["Library"]}
      title={
        <span ref={focus} tabIndex={-1} className="pg-lib-focus">
          {label}
        </span>
      }
      badges={
        <>
          <RoleTag role={role} />
          {file !== null && <StateFlag state={file.state} newer={newerApproval(file)} />}
        </>
      }
    >
      {read.result === null ? (
        <LoadingState reading={LIBRARY_COPY.reading} rows={3} />
      ) : !read.result.ok ? (
        <ErrorState
          title={LIBRARY_COPY.fileError}
          {...read.result.refusal}
          route={read.route}
          onRetry={read.again}
        />
      ) : (
        <FileBody file={read.result.value} />
      )}
    </Inspector>
  );
}

/** The newer approval of an earlier approved version, or ``null``. */
function newerApproval(file: LibraryFile): PromotionLine | null {
  return file.newer === null ? null : (file.promotions[file.newer] ?? null);
}

function FileBody({ file }: { readonly file: LibraryFile }) {
  return (
    <div data-source={sourceAttribute({ id: file.path, commit: null })}>
      {file.state === "differs" && (
        <p className="pg-banner pg-banner-error" role="note" data-state="differs">
          {LIBRARY_COPY.changedSinceApproved}
        </p>
      )}
      {file.state === "earlier" && (
        <p className="pg-banner pg-banner-queued" role="note" data-state="earlier">
          {earlierVersionWords(newerApproval(file)?.promoted ?? null)}
        </p>
      )}
      <InspectorSection label="Text">
        <div className="pg-lib-text">{file.text}</div>
      </InspectorSection>
      <InspectorSection label="Approval history">
        {file.promotions.length === 0 ? (
          <p className="pg-muted">{LIBRARY_COPY.noHistory}</p>
        ) : (
          <ol className="pg-list pg-lib-history">
            {file.promotions.map((line, index) => (
              <li key={`${String(index)}-${line.candidateId ?? ""}`} className="pg-list-row">
                <span className="pg-list-row-main">
                  <span className="pg-lib-history-when">
                    <PromotedAt line={line} />
                    <PromotedBy line={line} />
                  </span>
                </span>
                {file.wrote === index && <StatusTag status="wrote-this-file" strong />}
              </li>
            ))}
          </ol>
        )}
      </InspectorSection>
      <Technical>
        <dl className="pg-facts">
          <dt>{LIBRARY_COPY.path}</dt>
          <dd>
            <Id value={file.path} />
          </dd>
          <dt>Size</dt>
          <dd data-fact="size">
            <Quantity value={file.size} unit="B" />
          </dd>
          <dt>{LIBRARY_COPY.fingerprint}</dt>
          <dd>
            <Id value={file.sha256} />
          </dd>
          <dt>Source</dt>
          <dd>
            <SourceChip id={file.path} commit={null} compact />
          </dd>
        </dl>
        {file.promotions.length > 0 && (
          <ol className="pg-list pg-lib-prints" aria-label="Each approval's fingerprint">
            {file.promotions.map((line, index) => (
              <li key={`${String(index)}-${line.candidateId ?? ""}`} className="pg-list-row">
                <PromotedAt line={line} />
                {line.sha256 === null ? (
                  <span className="pg-muted">{LIBRARY_COPY.noDigest}</span>
                ) : (
                  <ShortDigest value={line.sha256} />
                )}
              </li>
            ))}
          </ol>
        )}
      </Technical>
    </div>
  );
}
