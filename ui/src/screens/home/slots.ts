/**
 * Where the run overview mounts what other parts of the app draw, each empty until that part is
 * in this build. An empty slot renders nothing, and the overview lays itself out without it.
 *
 * The download links are filled. To fill the robot's slot, replace its line with:
 *
 *   export { RobotPanel as RobotIn3D } from "../../models3d/RobotPanel";
 *
 * The props below are the ones the overview passes; a component given here takes them.
 */
import type { ComponentType } from "react";

/** The robot in 3D, the overview's hero panel: given the run's route base. */
export const RobotIn3D: ComponentType<{ readonly base: string }> | null = null;

/** The build files' download links: around them the run's route base once, then one file by the
 * sha256 its record names, and every file in one zip. */
export {
  DownloadsFrom as DownloadBase,
  Download as DownloadOne,
  DownloadAll as DownloadEverything,
} from "../common/Download";
