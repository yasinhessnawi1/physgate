/**
 * The download links of a run's build files: one file, or all of them in one zip.
 *
 * Each is a plain link the browser saves, reached by the keyboard like any link; nothing is
 * fetched by the page. The server answers only a file a screen lists, so a link is drawn only
 * for a file whose sha256 the screen shows. The run's base address is given once, around a
 * screen's detail, so each link names only its file.
 */
import { createContext, type ReactNode, useContext } from "react";

import { allBuildFilesRoute, buildFileRoute } from "../../api/buildFiles";
import { Icon } from "../../design/components/icons/Icon";

/** The words of the download links, and the line a drawing's STEP file is named on. */
export const DOWNLOAD_COPY = {
  one: "Download",
  all: "Download all build files",
  stepFile: "STEP file (AP242)",
} as const;

const Base = createContext<string | null>(null);

/** The run whose build files the links inside save. */
export function DownloadsFrom({
  base,
  children,
}: {
  readonly base: string;
  readonly children: ReactNode;
}) {
  return <Base.Provider value={base}>{children}</Base.Provider>;
}

/** Save one build file, by the sha256 the screen shows beside it. */
export function Download({ sha256, file }: { readonly sha256: string; readonly file: string }) {
  const base = useContext(Base);
  const href = base === null ? null : buildFileRoute(base, sha256);
  if (href === null) return null;
  return (
    <a
      className="pg-btn pg-btn-browse pg-btn-sm"
      href={href}
      download
      aria-label={`Download ${file}`}
      data-download={file}
    >
      <Icon name="download" />
      {DOWNLOAD_COPY.one}
    </a>
  );
}

/** Save every build file of the run in one zip. */
export function DownloadAll({ base }: { readonly base: string }) {
  return (
    <a
      className="pg-btn pg-btn-browse pg-btn-sm"
      href={allBuildFilesRoute(base)}
      download
      data-download="all"
    >
      <Icon name="download" />
      {DOWNLOAD_COPY.all}
    </a>
  );
}
