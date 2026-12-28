/**
 * The run overview's words: short labels a mechanical engineer reads at a glance. Every longer
 * sentence sits behind a fold on the screen that owns it.
 */
import type { Tone } from "../../design/components/layout/Card";
import type { ModuleState } from "./glance";

export const OVERVIEW_COPY = {
  title: "Run overview",
  parts: "parts in the design",
  toMake: "to make",
  toBuy: "to buy",
  toHave: "already on hand",
  passed: "checks passed",
  failed: "checks failed",
  warned: "checks warned",
  notChecked: "values not checked yet",
  notCheckedTip:
    "Values the physics gate has no rule for yet: not a pass and not a failure. The Gate checks screen lists them.",
  passedTip: "Checks the physics gate ran on real values and passed.",
  tasks: "design tasks",
  tries: "tries by the AI agents",
  costAtLeast: "at least",
  cost: "list-price estimate",
  costTip:
    "The AI's token use at the newest price sheet. Some calls could not be priced, so the true figure is higher.",
  time: "from start to the last record",
  gateOff: "The gate was off in this run: nothing was checked.",
  wouldPass: "checks would have passed",
  wouldFail: "checks would have failed",
  observedTip:
    "The gate only observed this run: a failure stopped nothing. These are what it would have done.",
  mapTitle: "How the modules connect",
  mapLead:
    "One box per design area, coloured by how its work ended. An arrow carries agreed values.",
  madeTitle: "What the run made",
  madeLead: "Click a picture to open it; download a file to use it.",
  resultTitle: "One key result",
  openScreen: "Open",
  waitingFor: "waiting for you",
  noNeed: "Nothing is waiting for you",
  whatIsPhysgate: "What is physgate?",
  manual: "Assembly manual",
  manualNone: "Not made for this run",
  noFiles: "This run made no files a screen lists.",
  noResult: "This run sealed no simulation of the whole design.",
  downloadAll: "Download all",
  robotCheck: "Whole-robot check",
  openSimulation: "Open the simulation",
  notDeclaredOpen: "Why it is not declared complete",
} as const;

/** A design area's name, as a mechanical engineer reads it. */
export const ROLE_WORDS: Readonly<Record<string, string>> = {
  sizing: "Sizing",
  control: "Control",
  firmware: "Firmware",
  mechanical: "Mechanical",
  electrical: "Electrical",
  integration: "Whole robot",
};

/** A role's name in words; a role the table does not hold is shown as written. */
export function roleWords(role: string): string {
  return ROLE_WORDS[role] ?? role;
}

/** How a design area's work ended, in one word, and its colour. */
export const MODULE_STATE: Readonly<Record<ModuleState, { word: string; tone: Tone }>> = {
  merged: { word: "Done", tone: "pass" },
  rejected: { word: "Rejected by a person, not delivered", tone: "fail" },
  "merged-unapproved": { word: "In the design, not approved by a reviewer", tone: "warn" },
  "rejected-by-rule": { word: "Rejected by a fixed rule, not delivered", tone: "fail" },
  "set-aside": { word: "Waiting for a person", tone: "warn" },
  running: { word: "Working", tone: "live" },
  tried: { word: "Not merged", tone: "fail" },
  "not-started": { word: "Not started", tone: "quiet" },
  "built-not-declared": { word: "Built, not declared complete", tone: "warn" },
  "unapproved-not-declared": {
    word: "Not approved by a reviewer, not declared complete",
    tone: "warn",
  },
};

/** A span of time as hours and minutes ("8 h 30 min"), or minutes alone under an hour. */
export function durationWords(ms: number): string {
  const minutes = Math.max(0, Math.round(ms / 60_000));
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `${String(rest)} min`;
  return rest === 0 ? `${String(hours)} h` : `${String(hours)} h ${String(rest)} min`;
}

/**
 * A figure in US dollars to the whole dollar. A lower bound is rounded down, so its "at least"
 * label never claims more than the record holds.
 */
export function dollarsWords(usd: number, atLeast: boolean): string {
  const shown = atLeast ? Math.floor(usd) : Math.round(usd);
  return `${String(shown)} USD`;
}
