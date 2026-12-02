/**
 * What the run made, as tiles: a picture where the run has one (the drawing sheet, the schematic),
 * an icon by kind otherwise, the file's plain name and size, and a download where this build
 * offers one. Each tile opens the screen that shows the file in full. The files are the ones the
 * Drawings and Design files screens list, read through the same routes; nothing is walked.
 */
import type { ComponentType, ReactNode } from "react";

import {
  type ListedModule,
  moduleDetail,
  moduleRoute,
  schematicImageRoute,
} from "../../api/designFiles";
import { drawingDetail, drawingRoute, type ListedDrawing, sheetRoute } from "../../api/drawings";
import { Icon, type IconName } from "../../design/components/icons/Icon";
import { hrefFor } from "../../shell/route";
import { quantityLabel } from "../../words/humanise";
import { useJson } from "../common/read";
import { DownloadOne as DownloadSlot } from "./slots";
import { OVERVIEW_COPY } from "./words";

/** The kinds of file a tile is made for, by the file's ending; any other file is not tiled. */
export const FILE_KINDS: readonly {
  readonly ending: RegExp;
  readonly name: string;
  readonly icon: IconName;
}[] = [
  { ending: /\.(step|stp)$/i, name: "3D model (STEP)", icon: "box" },
  { ending: /\.stl$/i, name: "Mesh for 3D printing (STL)", icon: "package" },
  { ending: /\.kicad_sch$/i, name: "Schematic (KiCad)", icon: "cpu" },
  { ending: /\.csv$/i, name: "Parts list (CSV)", icon: "table" },
];

/** A file's kind, by its ending; ``null`` for a file no tile is made for. */
export function kindOf(file: string): (typeof FILE_KINDS)[number] | null {
  return FILE_KINDS.find((k) => k.ending.test(file)) ?? null;
}

/** A size in bytes as kB, to the nearest whole one (at least 1). */
export function kilobytes(bytes: number): string {
  return `${String(Math.max(1, Math.round(bytes / 1000)))} kB`;
}

/** The last name of a path. */
function lastName(path: string): string {
  return path.split("/").at(-1) ?? path;
}

/** The run's listing of build files the server offers to save. */
export function buildFilesRoute(base: string): string {
  return `${base}/build-files`;
}

/** A file the build-file listing names, as the tiles read it. */
export interface ListedFile {
  readonly file: string;
  readonly sha256: string;
  readonly kind: string;
}

/**
 * The listing's files, each held to its shape: a line that is not one is left out, never guessed.
 * A server without the listing answers 404, and the tiles then show what they show without it.
 */
export function listedFiles(value: unknown): readonly ListedFile[] {
  const files =
    typeof value === "object" && value !== null ? (value as { files?: unknown }).files : [];
  if (!Array.isArray(files)) return [];
  return files.flatMap((raw: unknown) => {
    if (typeof raw !== "object" || raw === null) return [];
    const { file, sha256, kind } = raw as Record<string, unknown>;
    if (typeof file !== "string" || typeof kind !== "string" || typeof sha256 !== "string")
      return [];
    return /^[0-9a-f]{64}$/.test(sha256) ? [{ file, sha256, kind }] : [];
  });
}

/** The run's assembly manual, as the listing names it: its document (Markdown); or none. */
export function manualOf(files: readonly ListedFile[]): ListedFile | null {
  return files.find((f) => f.kind === "manual" && /\.md$/i.test(f.file)) ?? null;
}

/** Files whose bytes the records no longer bear out are never offered for download. */
const NOT_OFFERED = new Set(["changed", "conflict", "missing", "refused"]);

const Download: ComponentType<{ readonly sha256: string; readonly file: string }> | null =
  DownloadSlot;

function Tile({
  href,
  picture,
  icon,
  name,
  detail,
  download,
  off = false,
}: {
  readonly href: string | null;
  readonly picture?: string;
  readonly icon: IconName;
  readonly name: string;
  readonly detail: string;
  readonly download?: { readonly sha256: string; readonly file: string } | null;
  readonly off?: boolean;
}) {
  const face: ReactNode = (
    <>
      <span className="pg-tile-face">
        {picture === undefined ? (
          <Icon name={icon} size={32} />
        ) : (
          <img src={picture} alt="" loading="lazy" />
        )}
      </span>
      <span className="pg-tile-name">{name}</span>
      <span className="pg-tile-detail">{detail}</span>
    </>
  );
  return (
    <li className={off ? "pg-tile pg-tile-off" : "pg-tile"}>
      {href === null ? (
        <span className="pg-tile-open">{face}</span>
      ) : (
        <a className="pg-tile-open" href={href}>
          {face}
        </a>
      )}
      {Download !== null && download != null && (
        <span className="pg-tile-download">
          <Download sha256={download.sha256} file={download.file} />
        </span>
      )}
    </li>
  );
}

function DrawingTile({
  base,
  runKey,
  drawing,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly drawing: ListedDrawing;
}) {
  const detail = useJson(drawingRoute(base, drawing.part), drawingDetail);
  const sheet = detail.result?.ok === true ? detail.result.value.sheet : null;
  const served = drawing.sheet === "served";
  return (
    <Tile
      href={hrefFor(
        "orchestration",
        "drawings",
        new URLSearchParams({ run: runKey, part: drawing.part }),
      )}
      {...(served ? { picture: sheetRoute(base, drawing.part) } : {})}
      icon="pencil"
      name={`Drawing: ${quantityLabel(drawing.part)}`}
      detail={
        sheet === null
          ? "Drawing sheet (SVG)"
          : `Drawing sheet (SVG) · ${kilobytes(Number(sheet.size.value))}`
      }
      download={
        sheet !== null && sheet.state === "served" && drawing.stale !== "stale"
          ? { sha256: sheet.sha256, file: lastName(sheet.file) }
          : null
      }
    />
  );
}

function ModuleTiles({
  base,
  runKey,
  module,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly module: ListedModule;
}) {
  const read = useJson(moduleRoute(base, module.subtask), moduleDetail);
  if (read.result?.ok !== true) return null;
  const detail = read.result.value;
  const href = hrefFor(
    "orchestration",
    "design-files",
    new URLSearchParams({ run: runKey, module: module.subtask }),
  );
  const picturedCircuit = detail.circuits.find((c) => c.image.state === "served");
  return (
    <>
      {detail.files.map((row) => {
        const kind = kindOf(row.file);
        if (kind === null) return null;
        const isSchematic = /\.kicad_sch$/i.test(row.file);
        return (
          <Tile
            key={row.file}
            href={href}
            {...(isSchematic && picturedCircuit !== undefined
              ? { picture: schematicImageRoute(base, module.subtask) }
              : {})}
            icon={kind.icon}
            name={kind.name}
            detail={`${quantityLabel(lastName(row.file).replace(/\..*$/, ""))}${
              row.size === null ? "" : ` · ${kilobytes(Number(row.size.value))}`
            }`}
            download={
              row.sha256 === null || NOT_OFFERED.has(row.state)
                ? null
                : { sha256: row.sha256, file: lastName(row.file) }
            }
          />
        );
      })}
    </>
  );
}

function ManualTile({ base, runKey }: { readonly base: string; readonly runKey: string }) {
  const listing = useJson(buildFilesRoute(base), listedFiles);
  const manual = listing.result?.ok === true ? manualOf(listing.result.value) : null;
  if (manual === null)
    return (
      <Tile
        href={null}
        icon="book-open"
        name={OVERVIEW_COPY.manual}
        detail={OVERVIEW_COPY.manualNone}
        off
      />
    );
  return (
    <Tile
      href={hrefFor("orchestration", "drawings", new URLSearchParams({ run: runKey }))}
      icon="book-open"
      name={OVERVIEW_COPY.manual}
      detail="Assembly steps (Markdown)"
      download={{ sha256: manual.sha256, file: lastName(manual.file) }}
    />
  );
}

export function MadeFiles({
  base,
  runKey,
  drawings,
  modules,
}: {
  readonly base: string;
  readonly runKey: string;
  readonly drawings: readonly ListedDrawing[];
  readonly modules: readonly ListedModule[];
}) {
  return (
    <ul className="pg-tiles">
      {drawings.map((d) => (
        <DrawingTile key={d.part} base={base} runKey={runKey} drawing={d} />
      ))}
      {modules.map((m) => (
        <ModuleTiles key={m.subtask} base={base} runKey={runKey} module={m} />
      ))}
      <ManualTile base={base} runKey={runKey} />
    </ul>
  );
}
