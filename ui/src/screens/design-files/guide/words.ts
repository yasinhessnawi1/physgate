import type { Guide, Shown } from "../../../api/buildGuide";

/** The build guide's own words: its sections, its buttons and what each state says. */
export const GUIDE_COPY = {
  tab: "Build guide",
  filesTab: "All files",
  tabs: "Build guide or all files",
  none: "No guide yet. One is written by itself after an ordinary run has ended complete, unless it was switched off when the run was started. It uses the run's AI account: one real guide took 4 calls and 2.98 USD. A run that measures something, or that was driven to its end unattended, gets none by itself. A person can make one by hand at the terminal: the README says how, under “Make a build guide by hand”.",
  writing: {
    writing: "The build guide is being written",
    failed: "The build guide is not whole",
    notMade: "No build guide was made",
    kept: "The new build guide was not put in place",
    waiting: "The build guide waits for the usage limit",
  },
  stage: {
    reading: "Reading the run's files.",
    places: "Now: finding where the design puts each part.",
    assembly: "Now: the assembly steps.",
    wiring: "Now: the words of the wiring.",
    texts: "Now: what the robot is and what may go wrong.",
    checking: "Now: checking the whole guide.",
  },
  since: (started: string, minutes: number) =>
    `Started ${started.replace("T", " ").replace("Z", " UTC")}. It has at most ${String(minutes)} minutes.`,
  waitingUntil: (resets: string) =>
    `The account has used what it may for now. It can go on after: ${resets}.`,
  waitingUnknown: "The account has used what it may for now. The limit did not say when it ends.",
  again:
    "It is not tried again by itself. To make the guide by hand, a person starts the writer at the terminal: the README says how, under “Make a build guide by hand”. It begins from the start.",
  section: {
    assembly: "Assembly steps",
    wiring: "Words of the wiring",
    texts: "What it is and what may go wrong",
    guide: "The whole guide",
  },
  restShown: "What did pass the checks is shown below.",
  beforeShown: "Until then, the guide below is the one from before.",
  oldShown: "The guide below is the one from before. Nothing of this attempt is in it.",
  missing: "This part of the guide is missing. Nothing written for it passed the checks:",
  from: (commit: string) => `Written from commit ${commit.slice(0, 12)} of the design.`,
  nothing: {
    unfinished: "The run did not finish, so there is nothing to say here.",
    none: "The design gives nothing for this section.",
  },
  blocked: (names: readonly string[]) =>
    `No straight way in was found for: ${names.join(", ")}. In the picture it passes through other parts. Try to tilt it, or loosen what is in its way first.`,
  hangs: (why: string) => `It touches nothing in the picture. ${why}`,
  unwired: "Not in the design's wiring list",
  unwiredBody:
    "This guide does not show how to connect these parts, because the design does not say.",
  errorTitle: "The build guide could not be read",
  refusedTitle: "The build guide is not shown",
  refusedBody:
    "A guide is shown only when it passes every check. This one did not, for these reasons. The run's files are under All files.",
  sections: "Guide sections",
  loading: "Making the 3D view ready",
  failed: "The 3D view is not shown",
  failedBody: "The written steps work without it.",
  view: "3D view of the build. Arrow keys turn it, plus and minus zoom, Home resets it.",
  apart: "Take it apart",
  turn: "Turn by itself",
  stop: "Stop turning",
  zoomIn: "Zoom in",
  zoomOut: "Zoom out",
  resetView: "Reset the view",
  otherSide: "See the other side",
  back: "Back",
  next: "Next step",
  play: "Play",
  pause: "Stop",
  steps: "Assembly steps",
  stepOf: (n: number, of: number) => `Step ${String(n)} of ${String(of)}`,
  stepName: (n: number, title: string) => `Step ${String(n)}: ${title}`,
  parts: "Parts for this step",
  /** How many of a part; the run may not have recorded it. */
  times: (count: number | null, name: string) =>
    count === null ? `${name}: count not recorded` : `${String(count)} × ${name}`,
  tools: "Tools",
  rightWhen: "Right when",
  beforeYouStart: "Before you start",
  moreNotes:
    "The design has notes of its own on this step, which this guide does not show. “Where this comes from” at the end of the step says where they are. Read them, or ask someone who knows the design. Where they differ from this guide, follow the guide.",
  unshown: (first: number, last: number) =>
    `A note that is not shown here, ${first === last ? `line ${String(first)}` : `lines ${String(first)} to ${String(last)}`} of`,
  done: "Done",
  newParts:
    "New parts stand out: they are in one bright colour, or have a bright line round them. Drag to turn the picture. The left and right arrow keys change the step.",
  warning: "Careful",
  tip: "Tip",
  sources: "Where this comes from",
  fromRun: "This run",
  fromLog: (line: number) => `This run's event log, line ${String(line)}`,
  written: "Written after the run by an AI",
  byCode: "Written after the run by this program, from the design's own tables",
  byFitCheck: "Found after the run by a separate check of how the parts fit",
  bySimulation: "Found after the run by a simulation, and not on a real robot",
  arranged: "Arranged after the run: the design gives it no position",
  adjusted: (axis: string, by: number) =>
    `Adjusted after the run: moved ${String(Math.round(Math.abs(by) * 100) / 100)} mm along ${by < 0 ? "−" : "+"}${axis}`,
  fitted: (residual: number) =>
    `Adjusted after the run: the design gives it no position, and its holes, shaft and faces meet its neighbours here, to ${String(residual)} mm`,
  safety: "Safety",
  noPicture: "No picture of this part",
  noPosition: "Position not recorded in the design",
  notPictured: "Not in the picture.",
  notPlaced: "Not in the picture: the design does not record its place.",
  about: (name: string, said: string) => `${name}: ${said}`,
  noAssembly: "This guide has no assembly steps.",
  openPoints: "Open points in this design",
  foundAfter: "Open points found after the run, by a separate check of the fit",
  simulated: "Found after the run, by a simulation of the robot",
  foundHere: (title: string, text: string) =>
    `Open point, found after the run by a separate check of the fit. ${title}. ${text}`,
  runEnd: {
    finished: "The run finished.",
    finished_with_open_points: "The run finished, and leaves open points in the design.",
    unfinished: "This run did not finish, so the design is not complete.",
  },
  merged: "done",
  notMerged: "not done",
  goodToKnow: "Good to know",
  changes: "What this guide changed from the design",
  printed: "Printed",
  made: "Made from metal",
  making: "Cut and bent parts",
  made_: (name: string) => `Made: ${name}`,
  makerModel: "Maker's 3D model",
  datasheet: "Drawn from the datasheet",
  drawn: "Drawn by the app",
  leftToGet: (n: number) =>
    n === 0 ? "You have everything." : `${String(n)} ${n === 1 ? "thing" : "things"} left to get`,
  filter: "Filter the shopping list",
  everything: "Everything",
  askLab: "Ask the lab",
  onlyBuy: "Only what to buy",
  lab: "Ask the lab",
  labNote:
    "Ask a university lab first for what is marked. The mark is a guess about what labs keep.",
  supplyNote:
    "The tools and supplies are drawn as examples of their kind. Yours may look different.",
  toTop: "Back to top",
  each: "each",
  needed: (count: number) => `The build takes ${String(count)}.`,
  got: (name: string) => `Got it: ${name}`,
  print: "Print the parts",
  printed_: (name: string) => `Printed: ${name}`,
  download: "Download",
  copy: "Copy the program",
  copied: "Copied. Paste it into the Arduino IDE.",
  copyFailed: "Copying was blocked. Use Download instead.",
  wireColour: (name: string) => name.replace("_", " "),
  rails: "First, name your shared lines",
  wired: "Done, and each wire tugged gently",
  type: "Type",
  see: "What you see",
  reason: "Likely reason",
  fix: "What to do",
  open: { wire: "Open the wiring", program: "Open the programs", test: "Open the tests" },
  progress: (done: number, of: number) => `${String(done)} of ${String(of)} done`,
} as const;

/** The guide's sections, in the order they are followed, by the name its address carries. */
export const SECTIONS = [
  { id: "overview", title: "Overview", lead: "What you build" },
  { id: "get", title: "What to get", lead: "Parts, tools and where to find them" },
  { id: "print", title: "Print", lead: "The printed parts and their settings" },
  { id: "assemble", title: "Assemble", lead: "Put it together, one step at a time" },
  { id: "wire", title: "Wire", lead: "One picture at a time" },
  { id: "program", title: "Program", lead: "Load the programs" },
  { id: "test", title: "Test", lead: "The first time it has power, one thing at a time" },
  { id: "fix", title: "Fix problems", lead: "When something is wrong" },
] as const;
export type SectionId = (typeof SECTIONS)[number]["id"];

/**
 * Whether a section has something in it, or its absence is worth a word: one nothing passed for.
 * An empty one is left out of the menu, and its address still opens and says that it is empty.
 */
export function isListed(guide: Guide, section: SectionId): boolean {
  const texts = guide.missing.has("texts") && guide.run?.state !== "unfinished";
  switch (section) {
    case "overview":
      return true;
    case "get":
      return guide.shopping.length > 0;
    case "print":
      return guide.prints.length + guide.making.length > 0;
    case "assemble":
      return guide.assembly.length > 0 || guide.missing.has("assembly");
    case "wire":
      return guide.wiring.length + guide.unwired.length > 0 || guide.wiringNote !== null;
    case "program":
      return guide.program.length > 0;
    case "test":
      return guide.tests.length > 0;
    case "fix":
      return guide.troubles.length > 0 || texts;
  }
}

/** The section an address asks for; the overview for anything else. */
export function sectionOf(asked: string | null): SectionId {
  return SECTIONS.find((one) => one.id === asked)?.id ?? "overview";
}

/** The step an address asks for, counted from 1 there and from 0 here, held inside the guide. */
export function stepIndex(asked: string | null, count: number): number {
  const n = asked === null || !/^\d{1,3}$/.test(asked) ? 1 : Number(asked);
  return Math.max(Math.min(Math.max(n, 1), count) - 1, 0);
}

/** The eight sides a build is seen from, by how far round to its left the picture is taken. */
const SEEN_FROM = [
  "front",
  "front left",
  "left",
  "back left",
  "back",
  "back right",
  "right",
  "front right",
] as const;
const FORWARD_DEGREES = { "+x": 0, "+y": 90, "-x": 180, "-y": 270 } as const;

/** A picture of the build in words: where it is seen from, and what each arrow over it means. */
export function buildSays(
  { front, instances, parts }: Pick<Guide, "front" | "instances" | "parts">,
  { azimuth, arrows }: Extract<Shown, { kind: "build" }>,
): string {
  const named = (id: string): string => {
    const part = instances.find((one) => one.id === id)?.part;
    return parts.get(part ?? "")?.name ?? id;
  };
  const nose = front === null ? "" : named(front.at);
  const said = arrows.map((arrow): string => {
    switch (arrow.kind) {
      case "tilt_forward":
        return `An arrow over the top tips it forward, to the side with this part: ${nose}.`;
      case "drive_forward":
        return `An arrow points forward, to the side with this part: ${nose}.`;
      case "drive_back":
        return `An arrow points back, away from this part: ${nose}.`;
      case "turn_left":
        return "An arrow over the top turns it to its left.";
      case "turn_right":
        return "An arrow over the top turns it to its right.";
      case "wheel_forward":
        return `An arrow over the ${arrow.side} wheel rolls it forward.`;
      case "points_at":
        return `An arrow points at this part: ${named(arrow.at)}.`;
    }
  });
  if (front === null) return ["The finished build.", ...said].join(" ");
  const round = (((azimuth - FORWARD_DEGREES[front.forward]) % 360) + 360) % 360;
  const from = SEEN_FROM[Math.round(round / 45) % 8] ?? "front";
  return [`The finished build, seen from its ${from}.`, ...said].join(" ");
}
