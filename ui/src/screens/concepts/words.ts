/**
 * What the Concepts screen says, in one table. Every sentence states what a set's record holds
 * and nothing it does not: no alternative is called better, none is chosen, and no figure is
 * called a result.
 */
import type { AlternativeStatus, Facts, StoppedOn } from "../../api/concepts";
import type { StatusKind } from "../../design/components/status/StatusTag";
import { countOf } from "../../words/count";
import { quantityLabel } from "../../words/humanise";

export const CONCEPTS_COPY = {
  /** The label every view of this screen carries, always visible. */
  label: "For comparison only: not measured",
  labelBody:
    "Each set holds several candidate plans for one brief, compared by what its record states. No figure here is the result of a run, nothing on this page starts one, and a plan cannot be chosen here yet.",
  why: "Why?",
  technical: "Technical details",
  lede: "Concept alternatives: several candidate ways to divide one brief into modules, recorded side by side.",
  reading: "the concept alternatives",
  noFolderTitle: "No alternative concepts were generated for this run",
  noFolder:
    "This app was started without a folder of concept alternatives, so there is none to show.",
  noSetsTitle: "No alternative concepts were generated for this run",
  noSets: "The folder of concept alternatives holds no set.",
  listError: "The sets could not be listed",
  setError: "This set could not be shown",
  notASet: "This address names no set",
  sets: "Sets",
  comparison: "Alternatives side by side",
  coverage: "Requirement coverage",
  coverageNote:
    "Which criteria of which modules each plan says contribute to a system requirement, as the plan states it. A requirement a plan does not list is said so, never counted as zero.",
  coverageNotShown:
    "Not shown. This set was made without the integration role, so its plans allocate no system requirements and the record holds no coverage.",
  noPlan: "No plan",
  notListed: "Not listed in this plan",
  costNotReported: "Not reported",
  costNote: "List price, as the call's own result stated it.",
  noModule: "No module",
  noInterfaces: "No interface",
  firstCall: "Nothing: no earlier plan to differ from",
  detailNote: "The validator's or the call's own words:",
  /** Said of a set that stopped on marked material, wherever it is named. */
  stopped: "Stopped: a person must mark the version",
  stoppedBody:
    "Marked material was seen in a call's stream. Until a person has marked the version exposed, none of this set's alternatives is shown: not how a call ended, and nothing read from a plan.",
  withheld:
    "Marked material was seen in this call's stream, so nothing it answered is recorded, a plan included.",
} as const;

/** How a call ended, as a neutral state: none of these is a verdict of the gate or a reviewer. */
export const STATUS_KIND: Readonly<Record<AlternativeStatus, StatusKind>> = {
  proposed: "concept-proposed",
  failed: "concept-failed",
  withheld: "concept-withheld",
};

const STOP_WORDS: Readonly<Record<StoppedOn, string>> = {
  canary_seen: "Stopped: a person must mark the version.",
  usage_limit: "Stopped early: the account's usage limit was reached, so no further call was made.",
};

/**
 * How many calls were asked for and how many the record holds, with why it holds fewer. A set
 * the server does not show is said to be stopped for a person, whatever stop its record names.
 */
export function progressWords(
  asked: number,
  made: number,
  stoppedOn: StoppedOn | null,
  shown = true,
): string {
  const head = `${countOf(asked, "alternative")} asked for, ${countOf(made, "call")} recorded.`;
  if (!shown) return `${head} ${STOP_WORDS.canary_seen}`;
  if (stoppedOn !== null) return `${head} ${STOP_WORDS[stoppedOn]}`;
  if (made < asked)
    return `${head} Not finished: the record names no stop, so the calls ended before the next one was recorded.`;
  return head;
}

/** A failure's cause in words: the record's own name for it, spelt out and never explained. */
export function causeWords(cause: string): string {
  return quantityLabel(cause);
}

function quantities(n: number): string {
  return `${String(n)} ${n === 1 ? "quantity" : "quantities"}`;
}

/** What one plan measures as, from the record's own counts. */
export function factsWords(facts: Facts): string {
  const modules = `${countOf(Number(facts.modules.value), "module")} in ${countOf(Number(facts.rolesWithAModule.value), "role")}`;
  const interfaces = `${countOf(Number(facts.interfaces.value), "interface")} holding ${quantities(Number(facts.interfaceQuantities.value))}`;
  return `${modules}; ${interfaces}`;
}

/** What an interface is, from the record: who produces it and how many quantities it holds. */
export function interfaceWords(ownerRole: string, held: number): string {
  return `produced by ${ownerRole}, ${quantities(held)}`;
}

/** Who reads an interface, as the plan lists it; a plan whose form has no such list says so. */
export function consumersWords(consumers: readonly string[] | null): string {
  if (consumers === null) return "this plan's form lists no readers";
  if (consumers.length === 0) return "read by no module";
  return `read by ${consumers.join(", ")}`;
}

/** The earlier alternatives a call was asked to differ from, by their places. */
export function differsWords(places: readonly number[]): string {
  if (places.length === 0) return CONCEPTS_COPY.firstCall;
  return places.length === 1
    ? `Alternative ${String(places[0])}`
    : `Alternatives ${places.map(String).join(", ")}`;
}

export function alternativeTitle(index: number): string {
  return `Alternative ${String(index)}`;
}
