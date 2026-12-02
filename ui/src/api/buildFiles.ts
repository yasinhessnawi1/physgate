/**
 * A run's build files to save: one by the sha256 its screen shows, or all of them in one zip.
 *
 * The server serves only a file a screen already lists, found by the run and that sha256, never
 * by a path; the zip holds exactly those files. Both answer only this server's own page. The
 * list of them is a read like the screens' own.
 */
import { list, object } from "./check";

/** A sha256 as the server takes it for a build file: lowercase hex alone. */
export const SHA256_PATTERN = /^[0-9a-f]{64}$/;

/** All of the run's build files, in one zip. */
export function allBuildFilesRoute(base: string): string {
  return `${base}/build-files/all`;
}

/** One build file of the run, by its sha256; ``null`` when that is no sha256 the server takes. */
export function buildFileRoute(base: string, sha256: string): string | null {
  return SHA256_PATTERN.test(sha256) ? `${base}/build-files/${sha256}` : null;
}

/** The STEP file a drawing's record names (layout 2's ``pmi``), from its later fields; or none. */
export function stepFileOf(
  later: readonly (readonly [string, unknown])[],
): { readonly file: string; readonly sha256: string } | null {
  const pmi = later.find(([name]) => name === "pmi")?.[1];
  if (typeof pmi !== "object" || pmi === null) return null;
  const entry = (pmi as Record<string, unknown>).file;
  if (typeof entry !== "object" || entry === null) return null;
  const { file, sha256 } = entry as Record<string, unknown>;
  if (typeof file !== "string" || typeof sha256 !== "string" || !SHA256_PATTERN.test(sha256))
    return null;
  return { file, sha256 };
}

/** Every build file the run's screens offer: where it lies, its sha256, and what it is. */
export function buildFilesRoute(base: string): string {
  return `${base}/build-files`;
}

/** One build file as the list names it. */
export interface ListedBuildFile {
  readonly file: string;
  readonly sha256: string;
  /** Which screen offers it: ``drawing``, ``module``, ``picture``, ``manual``, or a later word. */
  readonly kind: string;
}

/** The list's answer, held to its shape; a line not of it is left out, never guessed. */
export function buildFilesListing(value: unknown): readonly ListedBuildFile[] {
  const files = object(value, "the build files").files;
  return list(files, "the build files").flatMap((raw) => {
    if (typeof raw !== "object" || raw === null) return [];
    const { file, sha256, kind } = raw as Record<string, unknown>;
    if (typeof file !== "string" || typeof kind !== "string") return [];
    if (typeof sha256 !== "string" || !SHA256_PATTERN.test(sha256)) return [];
    return [{ file, sha256, kind }];
  });
}
