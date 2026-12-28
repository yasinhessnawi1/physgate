/** The words of the 3D views. */

export const MODEL_COPY = {
  viewTitle: "3D view",
  robotTitle: "The robot in 3D",
  robotLede:
    "The kit as its maker models it, and beside it each part this run designed. The parts are " +
    "shown beside the kit, not placed on it: the run did not choose where they are mounted.",
  robotLedeNoKit:
    "Each part this run designed. No model of the kit was named when this screen's server was " +
    "started, so the run's parts are shown alone.",
  designed: "Designed by this run",
  kitAsPololu: "Kit, as Pololu models it",
  kitAsMaker: "Kit, as its maker models it",
  reading: "the 3D view",
  loading: "Loading the 3D model…",
  failed: "The 3D view could not be drawn",
  listError: "The run's 3D views could not be read",
  kitError: "The kit's model could not be read",
  noneTitle: "No 3D view of this part yet",
  noneBody:
    "A 3D view is made after the run, from the STEP file the drawing was made with. The sheet " +
    "beside it holds the part's dimensions.",
  noPartsTitle: "No part of this run has a 3D view yet",
  noPartsBody:
    "A 3D view is made after the run, from each STEP file its drawings hold. A run whose " +
    "parts were not drawn has none.",
  refusedTitle: "This 3D view is not shown",
  refusedSome: (n: number) =>
    n === 1 ? "This 3D view is not shown:" : `These ${String(n)} 3D views are not shown:`,
  unreadRow: "A 3D view's record could not be read",
  controls: "Turn, move and zoom the 3D view",
  hint:
    "Drag to turn, right-drag to move, the wheel to zoom. With the view chosen: arrows turn it, " +
    "Shift with an arrow moves it, + and − zoom, F fits it again.",
  turnLeft: "Turn left",
  turnRight: "Turn right",
  tiltUp: "Tilt up",
  tiltDown: "Tilt down",
  zoomIn: "Zoom in",
  zoomOut: "Zoom out",
  fit: "Fit",
  partsTitle: "Parts in this model",
  details: "Details",
  madeFrom: "Made from",
  trianglesTitle: "Triangles",
  helpButton: "How to move the view",
  noColour: "no colour in the file: drawn in the default shade",
  morePartsOf: (n: number) => `and ${String(n)} more parts, not listed`,
  choosePart: "Part designed by this run",
  viewOf: (what: string) => `3D view of ${what}`,
  partCaption: (part: string) => `${part}: to look at, not to measure; the sheet has the sizes.`,
  designedCaption: (part: string) =>
    `${part}, beside the kit, not on it: the run chose no mounting position.`,
  kitCaption: "As its maker publishes it. Nothing of this run is placed on it.",
  publishedAt: "Published at",
  facts: "Model file",
  triangles: (n: number) => `${n.toLocaleString("en-GB")} triangles`,
  within: "Tessellated within",
} as const;

/** Whether a published model's address is its maker Pololu's own. */
export function isPololu(url: string): boolean {
  try {
    const host = new URL(url).hostname;
    return host === "pololu.com" || host.endsWith(".pololu.com");
  } catch {
    return false;
  }
}
