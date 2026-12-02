/**
 * Where the run overview mounts what other parts of the app draw, each empty until that part is
 * in this build. An empty slot renders nothing, and the overview lays itself out without it.
 *
 * To fill a slot, replace its line with a re-export of the component, for example:
 *
 *   export { RobotPanel as RobotIn3D } from "../../models3d/RobotPanel";
 *   export { DownloadsFrom as DownloadBase, Download as DownloadOne, DownloadAll as DownloadEverything } from "../common/Download";
 *
 * The props below are the ones the overview passes; a component given here takes them.
 */
import type { ComponentType, ReactNode } from "react";

/** The robot in 3D, the overview's hero panel: given the run's route base. */
export const RobotIn3D: ComponentType<{ readonly base: string }> | null = null;

/** Around the files whose download links it holds: the run's route base, once. */
export const DownloadBase: ComponentType<{
  readonly base: string;
  readonly children: ReactNode;
}> | null = null;

/** Save one build file, by the sha256 the run's records name for it. */
export const DownloadOne: ComponentType<{ readonly sha256: string; readonly file: string }> | null =
  null;

/** Save every build file of the run in one zip. */
export const DownloadEverything: ComponentType<{ readonly base: string }> | null = null;
