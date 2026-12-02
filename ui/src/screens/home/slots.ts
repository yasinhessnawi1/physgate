/**
 * Where the run overview mounts what other parts of the app draw, each empty until that part is
 * in this build. An empty slot renders nothing, and the overview lays itself out without it.
 *
 * Every slot is filled: the robot in 3D and the build files' download links.
 *
 * The props below are the ones the overview passes; a component given here takes them.
 */
/** The robot in 3D, the overview's hero panel: given the run's route base. */
export { RobotPanel as RobotIn3D } from "../../models3d/RobotPanel";

/** The build files' download links: around them the run's route base once, then one file by the
 * sha256 its record names, and every file in one zip. */
export {
  DownloadsFrom as DownloadBase,
  Download as DownloadOne,
  DownloadAll as DownloadEverything,
} from "../common/Download";
