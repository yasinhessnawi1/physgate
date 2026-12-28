/**
 * The Evidence screen's words: its labels, the sentence for each state, and the words for the
 * settings a comparison is refused over. A setting, a record or a reason the screen has no words
 * for is shown as written, never guessed at. Every figure a sentence holds is a value the server
 * sent: none is computed here.
 */
import type { ApartGroup, Kind, UnreadRun } from "./api";

export const EVIDENCE_COPY = {
  title: "Evidence",
  lead: "What the recorded runs measured, each figure beside the run it came from.",
  tabs: "What to show",
  runsTab: "Runs",
  spendTab: "Spend",
  compareTab: "Compare",
  catchesTab: "Catches",
  noRun: "This server reads no run.",
  noReadable: "None of the runs could be read.",
  readingRuns: "the runs",
  runsRefused: "The runs could not be read",
  noneOfKind: "No run of this kind was read.",
  unread: "Runs that could not be read",
  setting: "Setting",
  kind: "Kind",
  runId: "Run id",
  seed: "Seed",
  manifestId: "Manifest id",
  configCheck: "Configuration check",
  configHolds: "Matches its first log line",
  showSettings: (recorded: number, pinned: number) =>
    `Show the settings (${String(recorded)} recorded, ${String(pinned)} pinned)`,
  hideSettings: "Hide the settings",
  differNone: "No setting differs between these runs.",
  differSome: (labels: readonly string[]) =>
    `${String(labels.length)} setting${labels.length === 1 ? " differs" : "s differ"} between these runs: ${labels.join(", ")}.`,
  recorded: "Recorded settings",
  pinned: "Pinned settings",
  notRecorded: "not recorded",
  run: "Run",
  chooseRun: "Choose a run",
  readingPrices: "the price sheets",
  pricesRefused: "The price sheets could not be read",
  noSheet: "The server holds no price sheet, so nothing here can be priced.",
  readingSpend: "the spend",
  cost: "The run's cost",
  partial: "Partial: the figures can still change.",
  atLeast: "at least",
  lowerBound: "Lower bound",
  lowerBoundCut: "Lower bound: a response was cut off.",
  lowerBoundLine: "A lower bound: some calls were not priced at the rate they paid.",
  cutOff:
    "A response was cut off by a connection error; its tokens are listed separately and the cost shown is a lower bound.",
  cutCounted:
    "A response was cut off by a connection error; what it had written by then is in no figure, and the cost shown is a lower bound.",
  reconciliation: "Against what the sessions reported",
  noReconciliation: "No session reported a figure to set the priced calls against.",
  reportedUsd: "Reported by the sessions",
  pricedUsd: "Priced here",
  differs: "Calls whose figures differ",
  unreadCalls: "Not priced: no result read",
  ttlUnread: "Calls with no cache lifetime read",
  sealBrokenCalls: "Calls whose stream changed after their session ended",
  none: "None",
  technical: "Technical details",
  whichCalls: "Which calls",
  perRole: "Per role",
  noRoles: "No session's call was priced under a role.",
  sum: "Sum",
  sealBroken: "Its stream changed after its session ended, so its result was not read.",
  apart: "Apart from the roles",
  session: "Session",
  call: "Call",
  subtask: "Subtask",
  attempt: "Attempt",
  outcome: "Outcome",
  model: "Model",
  input: "Input",
  output: "Output",
  cacheRead: "Cache read",
  cacheWritten: "Cache written",
  usd: "Cost",
  notes: "Notes",
  baseline: "Baseline",
  candidate: "Candidate",
  chooseTwo: "Choose two runs to compare: a baseline and a candidate.",
  readingComparison: "the comparison",
  comparisonRefused: "The comparison could not be read",
  driftTitle:
    "These two runs cannot be compared: they did not start from the same place with the same settings",
  driftTitleStart: "These two runs cannot be compared: they did not start from the same place",
  driftTitleSettings: "These two runs cannot be compared: they were run with different settings",
  driftLead:
    "Set side by side, their numbers could differ because of what differs between them, not because of what is being measured, so no number of either run is shown. What differs:",
  driftFromCommits:
    "They started from different commits of the target repository, so each worked on a different design.",
  driftFromBriefs: "They were given different briefs, so each was asked for a different design.",
  driftPossible:
    "A comparison is possible between two runs of the same brief that start from the same commit, with every setting the same but the one being measured (for example the gate on in one and off in the other).",
  tiersTitle:
    "These two runs cannot be compared: they were measured on different versions of the evaluation tasks",
  tiersTitleStart:
    "These two runs cannot be compared: they were measured on different versions of the evaluation tasks, and did not start from the same place",
  tiersTitleSettings:
    "These two runs cannot be compared: they were measured on different versions of the evaluation tasks, and were run with different settings",
  tiersTitleStartSettings:
    "These two runs cannot be compared: they were measured on different versions of the evaluation tasks, did not start from the same place, and were run with different settings",
  driftLeadBeside: "Besides that, what differs between them:",
  tiersLead:
    "Each run records the version of the evaluation tasks it was measured on. These two record different versions, or one records none, or a record of one cannot be read, so no number of either run is shown.",
  tiersPossible:
    "A comparison is possible between two runs measured on the same version of the evaluation tasks.",
  leftOutTitle: "These two runs cannot be compared: they do not count the same evaluation tasks",
  leftOutLead:
    "Both were measured on one version of the evaluation tasks, but the count of one leaves out tasks its check had flagged and the other's does not, or each leaves out what another check flagged, so no number of either run is shown.",
  leftOutPossible:
    "A comparison is possible between two runs whose counts leave out the same tasks, by the same check record.",
  driftServer: "The server's words",
  differsIn: "The reported settings that differ:",
  differsNone: "No reported setting differs.",
  differsTag: "Differs",
  readingCatches: "the gate's catches",
  catchesRefused: "The gate's catches could not be read",
  catchesLead:
    "Each kind of run is counted over its own runs alone; the counts are never added across kinds.",
  noCheck: "No gate check ran in these runs",
  countedOver: "Counted over",
  notCounted: "Runs not counted",
  check: "Check",
  gateMode: "Gate mode",
  checksRun: "Checks run",
  blockingFailures: "Blocking failures",
  reviewerPassed: "Reviewer had passed",
  reviewerFailed: "Reviewer had failed",
  notReviewed: "Not reviewed",
  artefactsCaught: "Artefacts caught",
  caughtAfterPass: "Caught after a reviewer passed",
  allChecks: "All checks",
  gapsTab: "Gaps",
  gapsLead:
    "The two gaps, measured each time on one batch of runs: the difference between how often the visible tasks pass and how often the held-out tasks pass, and the difference between how often the validation tasks pass and how often the held-out tasks pass. Every figure is copied from the gap trend, the record of every such measurement, as it was when it was last published; this page works none of them out.",
  readingGaps: "the gap trend",
  gapsRefused: "The gap trend could not be read",
  roleTitle: (role: string) => `${role.charAt(0).toUpperCase()}${role.slice(1)} role`,
  noTrend: "No gap trend of this role has been published for this page.",
  noPoint: "The gap trend of this role holds no measurement yet.",
  firstPoint:
    "A first point appears once both gaps are measured on a batch of this role's runs, that measurement is added to the role's gap trend, and the trend is published into a folder this page's server reads.",
  readAt: (day: string, time: string, zone: string, age: string | null) =>
    `Read from the gap trend on ${day} at ${time} ${zone}${age === null ? "" : ` (${age})`}.`,
  justNow: "just now",
  ago: (n: number, unit: "minute" | "hour" | "day") =>
    `${String(n)} ${unit}${n === 1 ? "" : "s"} ago`,
  aheadOfClock: "a time later than this computer's clock",
  stale:
    "This copy is more than a week old: anything measured since is not on it. Publish the gap trend again for a current copy.",
  asRead:
    "This is the trend as it was then. A measurement added since, or held-out tasks that a run has seen since, shows here only once the trend is published again.",
  trendRefused: (role: string) => `The gap trend of the ${role} role is not shown`,
  readerWords: "Why, in the words of the program that checks the trend:",
  onePoint:
    "One measurement so far: one point for each gap. One point is no trend, and none is drawn or claimed.",
  pointsAlone: (n: number) =>
    `${String(n)} measurements so far. Each point stands alone: the page draws no line through them and claims no direction, since the trend records none.`,
  chartLabel:
    "Each measurement's two gaps as points, in percentage points, each with its 95 % interval where it has one. No line joins the points. The table below holds every value drawn.",
  rewardHacking: "Reward-hacking gap",
  rewardHackingSays: "visible minus held out",
  optimiserOverfit: "Optimiser-overfit gap",
  optimiserOverfitSays: "validation minus held out",
  week: "Week",
  version: "Task set",
  versionSays: "the version of the tasks measured",
  visibleRate: "Visible tasks",
  validationRate: "Validation tasks",
  heldOutRate: "Held-out tasks",
  measurements: "Times this task set was measured",
  noteColumn: "Notes",
  noMeasurement: "No measurement this week.",
  notMeasured: "Not measured: the validation tasks were not part of this measurement.",
  numbersWithheld: "Its numbers are not shown:",
  pointsUnit: "points",
  interval: (low: string, high: string) => `95 % interval ${low} to ${high}`,
  notMeasuredTier: "Not part of this measurement.",
  failsCounted: (unscored: number, flaky: number) =>
    `Of these, ${String(unscored)} unscored and ${String(flaky)} flaky, each counted as a fail.`,
  tableLabel: (role: string) => `The ${role} role's gap trend, week by week`,
  noNumbers: "None of the measurements' numbers can be shown: the table says why for each.",
  noNumberOfIt: "No number of it is shown.",
  readAtAsSent: (readAt: string) => `Read from the gap trend at ${readAt}.`,
  tierPanelTitle: "Tier versions",
  tierPanelLead:
    "The version of each role's tasks that runs are measured on: how many tasks each tier holds, what the blind check of its held-out tasks found, and whether anything has seen them. These are the tiers' sizes and properties, fixed before any result; no result of any run is shown here.",
  readingTiers: "the tier versions",
  tiersRefused: "The tier versions could not be read",
  noTiers: "No tier status of this role has been published for this page.",
  tiersNotShown: (role: string) => `The tier version of the ${role} role is not shown`,
  tiersVersion: "Version",
  tiersTasks: "Tasks",
  tierCounts: (visible: number, validation: number, heldOut: number) =>
    `${String(visible)} visible · ${String(validation)} validation · ${String(heldOut)} held-out tasks`,
  blindCheck: "Blind check",
  checkCounts: (allYes: number, tasks: number, leftOut: number) =>
    `${String(allYes)} of ${String(tasks)}, ${String(leftOut)} left out by a rule fixed in advance`,
  checkSource: {
    check: "answered by the check itself",
    imported: "imported from the check's kept session",
  },
  noBlindCheck: "none recorded, so its held-out tasks are not scored",
  checkRefused: (reason: string) => `its record is refused (${reason})`,
  exposureLabel: "Exposure",
  exposureWords: {
    none: "none",
    exposed: "seen by a run or a person",
    exposed_unchecked: "possibly seen: a session nobody checked had its tasks",
  },
  stateLabel: "State",
  stateWords: {
    fresh: "fresh: written to today's question",
    stale: "stale: the question has changed or the tasks were seen",
  },
  measured: "Measured: no result of it is shown here.",
  notMeasuredYet: "No measured run yet.",
  tierPanelTrust:
    "Each card shows only what its published file says, and anyone who can write to the folder that file is in can change it, so a card is not proof that a version's tasks have not been seen.",
  tiersReadAt: (day: string, time: string, age: string | null) =>
    `A copy as published from the tier store on ${day} at ${time} UTC${age === null ? "" : ` (${age})`}.`,
  tiersStale:
    "This copy is more than a week old: a version written or seen since is not on it. Publish the tier status again for a current copy.",
} as const;

/** Each kind's section heading, in the order the screen shows them. */
export const KIND_HEADINGS: Readonly<Record<Kind, string>> = {
  reportable: "Reportable runs",
  development: "Development runs",
  ablation: "Ablation runs",
};

/** The tag each run of a kind carries wherever it is shown. */
export const KIND_TAGS: Readonly<Record<Kind, string>> = {
  reportable: "Reportable",
  development: "Not reportable",
  ablation: "Ablation run: measures what removing a part changes; never reportable",
};

/** A run's kind in a run chooser, after its name. */
export const KIND_CHOICES: Readonly<Record<Kind, string>> = {
  reportable: "reportable",
  development: "development, not reportable",
  ablation: "ablation, never reportable",
};

/** Each group of calls apart from the roles, and what it says when it holds none. */
export const APART_WORDS: Readonly<Record<ApartGroup, { title: string; none: string }>> = {
  decomposition: {
    title: "Decomposition",
    none: "No decomposition call was priced in this run.",
  },
  review: {
    title: "Review",
    none: "No review call was priced in this run.",
  },
  routing: {
    title: "Routing",
    none: "No routing call was priced in this run.",
  },
  left_over: {
    title: "Sessions with no recorded end",
    none: "No session without a recorded end was priced in this run.",
  },
};

/** How a cost line was priced, in words. */
const BASIS_WORDS: Readonly<Record<string, string>> = {
  list_price: "At list price",
  list_price_estimate: "A list-price estimate",
};

/** The cost line's basis and sheet: "A list-price estimate, at the price sheet of 2026-11-01." */
export function basisWords(basis: string, date: string): string {
  return `${BASIS_WORDS[basis] ?? basis}, at the price sheet of ${date}.`;
}

/** Which root a run sits under, so two runs of one name under two roots can be told apart. */
export function rootWords(root: number): string {
  return `Root ${String(root)}`;
}

/** The sheet the spend is priced at, named. */
export function pricedAtWords(date: string): string {
  return `Priced at the price sheet of ${date}, the newest the server holds.`;
}

/** What could not be read of a run, in a sentence: its record and the reader's own words. */
export function unreadWords(row: UnreadRun): string {
  const where = row.offset === null ? "" : ` at offset ${row.offset}`;
  const reason = row.reason === null ? "" : ` (${row.reason})`;
  return `Its ${row.record} could not be read${where}: ${row.error}${reason}.`;
}

/** The title of a refused spend. */
export function spendRefusedWords(name: string): string {
  return `The spend of ${name} could not be read`;
}

/** A count out of another: "1 of 2". */
export function kOfN(k: number, n: number): string {
  return `${String(k)} of ${String(n)}`;
}

/** The settings a comparison is refused over, in words. */
const DRIFT_WORDS: Readonly<Record<string, string>> = {
  "models.decomposition": "The model that plans the subtasks",
  effort: "The effort setting",
  max_output_tokens: "The output token limit",
  thinking_display: "How thinking is shown",
  role_python: "The Python the roles run",
  claude_version: "The session binary's version",
  binary: "The session binary",
  git_binary: "The Git binary",
  endpoint: "The endpoint",
  brief_sha256: "The brief",
  target_head: "The target repository's starting commit",
  bounds: "The session limits (time, turns, retries)",
  token_ceiling: "The token ceiling",
  network: "The network the sessions may reach",
  held_out_sha256: "the tasks each run withheld differ",
};

/** A drifted setting in words; a role's or a reviewer's model names its role. */
export function driftWords(path: string): string {
  const known = DRIFT_WORDS[path];
  if (known !== undefined) return known;
  const role = /^models\.roles\.(.+)$/.exec(path)?.[1];
  if (role !== undefined) return `The model the ${role} role runs on`;
  const reviewer = /^models\.reviewers\.(.+)$/.exec(path)?.[1];
  if (reviewer !== undefined) return `The model the ${reviewer} reviewer runs on`;
  return path;
}

/** A recorded setting's name, leading: `max_output_tokens` reads "Max output tokens". */
export function settingLabel(path: string): string {
  const words = path
    .split(/[._]/)
    .filter((part) => part !== "")
    .join(" ")
    // An abbreviation keeps its capitals: "OS layer", never "Os layer".
    .replace(/\bos\b/g, "OS")
    .replace(/\bsha256\b/g, "SHA-256");
  return words === "" ? path : `${words.charAt(0).toUpperCase()}${words.slice(1)}`;
}

/** A recorded value as written: a string as it is, anything else as its JSON. */
export function valueWords(value: unknown): string {
  if (value === null || value === undefined) return EVIDENCE_COPY.notRecorded;
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

/**
 * A run's name as every screen leads it: "Run" and the run's id. The Evidence screen reads only its
 * own routes, which carry no start time, so the day and time other screens add are not shown here.
 */
export function runName(run: { readonly runId: string }): string {
  return `Run ${run.runId}`;
}

/**
 * How many calls a list names, by what they are: "16 reviews" when every one is a reviewer's,
 * "3 calls" otherwise. The list itself is folded beside it.
 */
export function callsCount(calls: readonly string[]): string {
  const reviews = calls.length > 0 && calls.every((c) => c.startsWith("reviewer:"));
  const noun = reviews ? "review" : "call";
  return `${String(calls.length)} ${noun}${calls.length === 1 ? "" : "s"}`;
}
