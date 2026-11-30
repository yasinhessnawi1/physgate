/**
 * The Drawings screen's words: its labels and the sentence for each state. A state, a verdict or
 * a field the screen has no words for is shown as written, never guessed at, and never as a pass,
 * as current or as released. Every figure shown is a value the server sent.
 */
export const DRAWINGS_COPY = {
  title: "Drawings",
  lede: "The drawings made from this run's parts: each sheet as it was written, what its checks found, whether the part changed since, and whether a person released it. Nothing here decides or changes anything.",
  noRunTitle: "No run to show yet",
  noRunBody: "A run's drawings appear here once a run is recorded on this machine.",
  readingRun: "the run's drawings",
  readingDrawing: "the drawing",
  listTitle: "Drawings of this run",
  noneTitle: "No drawings in this run",
  noneBody:
    "Drawings are made from a run's parts after the run ends. None has been made for this run.",
  listError: "The run's drawings could not be read. Nothing is shown rather than a partial list.",
  drawingError: "This drawing could not be read. Nothing of it is shown.",
  rowRefused: "could not be read",
  rowUnread: "A drawing the page could not read",
  drawingOf: (part: string) => `Drawing of ${part}`,
  notForManufacture: "Not for manufacture",
  whyNot: "Why",
  released: "Released",
  releasedBody: "A person released this drawing, it is current, and every check passes.",
  staleTitle: "STALE",
  staleBody:
    "The part changed after this drawing was made. A drawing is made again from the part, never patched.",
  madeFrom: "Drawing made from",
  partNow: "The part now",
  unknownTitle: "Not checked against the part",
  sheetTitle: "Sheet",
  sheetAlt: (part: string) =>
    `The drawing sheet of ${part}: its views, its overall dimensions and its title block`,
  sheetRefused: "The drawing file is not shown",
  sheetFile: "File",
  titleBlockTitle: "Title block",
  field: "Field",
  value: "Value",
  recordTitle: "From the drawing's record",
  sheetSize: "Sheet",
  scale: "Scale",
  units: "Units",
  projection: "Projection",
  recordFile: "Record",
  whatIsShown: "What this drawing is",
  leftOut: "What it leaves out",
  checksTitle: "Checks",
  check: "Check",
  verdict: "Verdict",
  found: "What it found",
  checksNotRun: "The checks were not run",
  releaseTitle: "Release",
  openQueue: "Open the Queue",
  openItem: "Open the queue item",
  forgedTitle: "The release file does not match the queue",
  forgedBody:
    "A file beside this drawing claims a person approved it, and the approval queue does not bear that out: it holds no such decision for this drawing as it is now, or the file could not be read. The drawing is not released.",
  inQueue: "What the queue holds",
  claimed: "What the release file claims",
  decidedInQueue: "A drawing is released by a person's decision in the Queue, never here.",
  item: "Queue item",
  decision: "Decision",
  laterTitle: "More in this drawing's record",
} as const;

/** A check's name as a person reads it. */
export const CHECK_NAMES: Readonly<Record<string, string>> = {
  part: "Made from the part as it is now",
  file: "The files are the ones the record names",
  views: "Every view is drawn",
  "title block": "The title block is complete",
  dimensions: "The dimensions match the part",
  // The lines a later record layout's checker adds.
  datum: "The datum is the one the part gives",
  holes: "Every hole is placed and toleranced",
  fits: "Every fit is the table's",
  pmi: "The exchange file carries what the record says",
};

/** A title block field's name as a person reads it; another field reads as written, spaced. */
export const FIELD_NAMES: Readonly<Record<string, string>> = {
  part: "Part",
  units: "Units",
  scale: "Scale",
  geometry_hash: "Geometry hash",
  drawn_from: "Drawn from",
  projection: "Projection",
  generator: "Generator",
};

/** A later record layout's field as a person reads it; another reads as written, spaced. */
export const LATER_NAMES: Readonly<Record<string, string>> = {
  datum: "Datum",
  holes: "Holes",
  fit_table: "Fit table",
  pmi: "Exchange file with manufacturing information",
};

/** An overall dimension's name as a person reads it. */
export const DIMENSION_NAMES: Readonly<Record<string, string>> = {
  length_x: "Length along x",
  width_y: "Width along y",
  height_z: "Height along z",
};

/** A name the screen has no words for, with its underscores as spaces. */
export function spaced(name: string): string {
  const words = name.replaceAll("_", " ").trim();
  return words === "" ? name : words.charAt(0).toUpperCase() + words.slice(1);
}

/** Whether the part changed since, in a word. Only ``current`` and ``stale`` have their own. */
export function staleWord(state: string): string {
  if (state === "current") return "Current";
  if (state === "stale") return "Stale";
  if (state === "unknown") return "Not checked against the part";
  return spaced(state);
}

/**
 * The release's state in words: the approval queue's own standing for the drawing as it is now.
 * Only ``released`` reads as a release.
 */
export function releaseWords(state: string): string {
  const known: Readonly<Record<string, string>> = {
    no_item: "Not released: the queue holds no release item for this drawing",
    open: "Not released: its release item is open in the queue, and no person has decided it",
    rejected: "Not released: a person rejected it in the queue",
    not_bound: "Not released: the decision in the queue is not an approval of the item as shown",
    stale_item:
      "Not released: the queue's release items are for an earlier version of this drawing",
    mismatch: "Not released: the release file does not match the queue",
    queue_unread: "Not released: the run's queue could not be read",
    released: "Released by a person's approval in the queue",
  };
  return known[state] ?? `Not released: ${spaced(state).toLowerCase()}`;
}

/** The release's state as the list's short word. */
export function releaseWord(state: string): string {
  return state === "released" ? "Released" : "Not released";
}
