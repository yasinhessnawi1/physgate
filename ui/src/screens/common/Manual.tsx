/**
 * The run's assembly manual: its document and the record of its inputs, as a person made them
 * after the run into the run's own ``manual`` folder, each with its download.
 *
 * Read from the run's list of build files, which names them with their sha256; nothing of the
 * manual is drawn here. A run with none says so.
 */
import { buildFilesListing, buildFilesRoute } from "../../api/buildFiles";
import { Id } from "../../design/components/data/Id";
import { Download, DownloadsFrom } from "./Download";
import { useJson } from "./read";

export const MANUAL_COPY = {
  title: "Assembly manual",
  none: "No assembly manual is in this run's folder.",
  unread: "The run's list of build files could not be read",
} as const;

export function Manual({ base }: { readonly base: string }) {
  const listed = useJson(buildFilesRoute(base), buildFilesListing);
  if (listed.result === null) return null;
  const files = listed.result.ok ? listed.result.value.filter((f) => f.kind === "manual") : [];
  return (
    <section className="pg-card pg-panel" aria-label={MANUAL_COPY.title}>
      <header className="pg-panel-head">
        <h3 className="pg-panel-title">{MANUAL_COPY.title}</h3>
      </header>
      {!listed.result.ok ? (
        <p className="pg-panel-empty">{MANUAL_COPY.unread}.</p>
      ) : files.length === 0 ? (
        <p className="pg-panel-empty">{MANUAL_COPY.none}</p>
      ) : (
        <DownloadsFrom base={base}>
          {files.map((one) => (
            <p key={one.file} className="pg-panel-note pg-figure-line" data-manual-file={one.file}>
              <Id value={one.file} copy={false} /> <Download sha256={one.sha256} file={one.file} />
            </p>
          ))}
        </DownloadsFrom>
      )}
    </section>
  );
}
